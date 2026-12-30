"""
Coordinator wake-trigger worker for the `lazy-review.coordinator-watch` git-watch routine.

Invoked once per git-watch tick by a `type: git`, `watch: changed_files` routine. The routine's
default `group: "all"` hands the daemon's whole tick over as one JSON argv — `{dir: ".", paths:
[...], sha, author_name, author_email}` — and this worker fans it out per path, judging every
changed document under review in turn; the plain single-file item `(path, status, sha,
author_name, author_email)` is still accepted as one unit of its own. A grouped item's `sha` and
author name the range's last commit, which may not touch a given document at all, so each per-path
unit is re-keyed to that document's own last commit before any trigger is read: every trigger
judges the file's own commit. A path whose dispatch raises is reported back to the daemon as the
last stdout line, `{"failed_paths": [...]}`, with a non-zero exit, so only those paths are retried
next tick. Four wake triggers are checked in order — `review-entry` (a document just opted into
review), `job-done` (the postman raised a `pending_wake` after landing a payload), `command` (a
non-empty `[!todo]` command callout outside code fences and foreign protected sections),
`operator-edit` (a non-bot commit) — and the first
that fires dispatches one `review.coordinator` expert job via the `lazycortex-core dispatch-job`
CLI (the § 1c plugin-boundary contract). A ticked question option is not a trigger of its own: the
tick normally arrives in an operator commit, wakes `operator-edit`, and the coordinator reads it
out of the document's own report. A tick that a bot commit carried in still wakes `operator-edit`
— a tick is an operator gesture by system invariant (bots never tick), so a fresh `- [x]` appearing
between the pre-commit blob and the current text fires the trigger regardless of the commit's
author.

Both markers this worker reads live in `job_markers.py`'s gitignored runtime sidecar rather than
in the document, so neither writing nor clearing one costs a commit and neither is reachable by an
operator's hand-edit. The `coordinator_job` marker enforces one active coordinator job per
document: naming a bundle that is still running is a silent skip, checked before any trigger, while
naming a finished, dead, cancelled, or vanished bundle clears the marker and the same invocation
carries on to trigger resolution.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_error_report as _error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_note_ops as _note_ops  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import parser as _parser  # noqa: E402  # pylint: disable=wrong-import-position,deprecated-module,import-error
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    BotIdentity, CoreCommand, EnvVar, JobFile, JobKey, JobMarker, Paths, PluginErrorCause, PluginErrorIncident,
    ReviewKey, ReviewProtocol, Trailer,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The fixed expert this worker ever dispatches — one persona for every document, never resolved
# from a review class (unlike the per-document main-writer resolution the review loop itself does).
_COORDINATOR_EXPERT = "review.coordinator"

# Wire keys on a `changed_files` git-watch item (`lazycortex-core`'s `routine_types._compute_git_items`).
# `paths` / `dir` are the grouped-unit keys the default `group: "all"` adds; `path` is the file-level one.
_ITEM_PATH = "path"
_ITEM_PATHS = "paths"
_ITEM_DIR = "dir"
_ITEM_SHA = "sha"
_ITEM_AUTHOR_NAME = "author_name"
_ITEM_AUTHOR_EMAIL = "author_email"

# The git pathspec magic that makes one path match itself only, never as a glob.
_LITERAL_PATHSPEC = ":(literal)"

# The partial-failure line a `command` worker prints LAST on stdout so the daemon narrows the retry
# to the named subset of the unit's `paths` (`lazy-core.routine-types-schema.md`).
_FAILED_PATHS = "failed_paths"

# The share of the routine's timeout after which no further document of a unit is started; the document under way
# keeps the rest to finish in.
_BUDGET_SHARE = 0.5

# The exit code of a tick the runtime asked to stop, the shell's code for a SIGTERM.
_TERMINATED_EXIT = 143

# Bound on the buried-operator window scan — how many of the document's own commits below the item's sha are
# examined before giving up, whether the window ends at the sidecar's `last_seen_sha` cursor or, with no cursor, at
# the commit that opened the review.
# limit: a window wider than this many commits on ONE document loses the rescue; widen the cap if a real repo ever
# produces such a burst
_WINDOW_SCAN_CAP = 50

# Terminal markers `lazycortex-core` writes into a job bundle. A bundle carrying any of them has
# stopped running, whatever the sidecar's `coordinator_job` still claims.
_TERMINAL_MARKERS = (JobFile.DONE, JobFile.DEAD, JobFile.CANCELLED)

# Internal result flag of a silent skip on a live coordinator job; `dispatch_coordinator` drops it before returning.
_HELD_BY_LIVE_JOB = "_held_by_live_job"

# A ticked option line inside any callout — the shape every operator gesture takes (the approve
# checkbox, a question option, a decision-candidate verdict). Bots never tick, by system invariant.
_TICKED_LINE_RE = re.compile(r"^>\s*-\s*\[x\]", re.IGNORECASE)

# The `review` settings key listing the addresses bots used to commit under before they were renamed or retired.
FORMER_BOT_EMAILS_KEY = "former_bot_emails"

# Error raised for a settings layer that is not valid JSON, filled with the repo's `.claude` dir and core's own
# report.
UNPARSEABLE_SETTINGS_TEMPLATE = "unparseable settings under {path}: {detail}"
# Stderr line for a git-watch item argument that is not valid JSON, filled with the raw argument.
MALFORMED_ITEM_TEMPLATE = "malformed git-watch item JSON: {item!r}\n"


# ----------------------------------------------------------------------------------------
class _Trigger:
  """
  Coordinator wake-trigger tokens compared as strings, in the order they are checked.

  Attributes:
    REVIEW_ENTRY: A document was just opted into review.
    JOB_DONE: The postman landed a dispatched job's payload and raised the pending wake.
    COMMAND: An open operator command stands outside code fences and foreign protected sections.
    OPERATOR_EDIT: A non-bot commit landed on an already-active document.
  """

  # A document was just opted into review.
  REVIEW_ENTRY = "review-entry"
  # The postman landed a dispatched job's payload and raised the pending wake.
  JOB_DONE = "job-done"
  # An open operator command stands outside code fences and foreign protected sections.
  COMMAND = "command"
  # A non-bot commit landed on an already-active document.
  OPERATOR_EDIT = "operator-edit"



# ----------------------------------------------------------------------------------------
# The protocols a coordinator job carries, keyed by its wake trigger; a trigger absent here takes the common
# playbook alone.
_TRIGGER_PROTOCOLS: dict[str, tuple[str, ...]] = {
    _Trigger.REVIEW_ENTRY: (
        ReviewProtocol.COORDINATION_PLAYBOOK, ReviewProtocol.DISPATCHER_CALLOUTS, ReviewProtocol.ENTRY_PLAYBOOK,
    ),
    _Trigger.COMMAND: (
        ReviewProtocol.COORDINATION_PLAYBOOK, ReviewProtocol.DISPATCHER_CALLOUTS, ReviewProtocol.COMMANDS_PLAYBOOK,
    ),
}
# The protocols of a coordinator job whose trigger has no slice of its own.
_COMMON_PROTOCOLS: tuple[str, ...] = ( ReviewProtocol.COORDINATION_PLAYBOOK, ReviewProtocol.DISPATCHER_CALLOUTS )
# The protocols a coordinator job is handed by name; every other protocol of the job is handed over as text.
_NAMED_PROTOCOLS: frozenset[str] = frozenset({ ReviewProtocol.DISPATCHER_CALLOUTS })

# The keys of a protocol the dispatcher names as an object so the runtime hands it to the expert as text: its
# reference and the mark.
_LINK_REF = "ref"
_LINK_EMBED = "embed"
# The key of a computed bundle entry: the command whose output the runtime writes to the entry's path at claim and
# hands to the expert as text.
_LINK_COMMAND = "command"
# The job-dir path the note's structural report is written to at claim.
_PARSE_NOTE_INPUT = "context/parse-note.json"
# The command vector of the note's structural report: this plugin's CLI and its read-only report verb.
_PARSE_NOTE_COMMAND: tuple[str, ...] = ( "lazycortex-review", "parse-note" )

# The payload key naming the wake trigger a coordinator job was queued for.
PAYLOAD_TRIGGER = "trigger"
# The payload key naming the failed coordinator job a repair dispatch replaces.
RETRY_OF = "retry_of"
# The trigger a repair dispatch carries when the failed job's own trigger cannot be read.
DEFAULT_RETRY_TRIGGER = _Trigger.OPERATOR_EDIT

# The wake triggers a settle is asked about first; a job-done wake has its own mechanical path.
_SETTLED_TRIGGERS = frozenset({ _Trigger.OPERATOR_EDIT, _Trigger.REVIEW_ENTRY })
# The keys and value of a settle's record: a move made, with its case and its commit.
_SETTLE_PATH = "path"
_SETTLE_MECHANICAL = "mechanical"
_SETTLE_CASE = "case"
_SETTLE_SHA = "sha"


# --------------------------------------------------------------- settings + bot-identity


def _to_repo_rel(asset_note: Path, repo: Path) -> Path:
  """
  Relativize a document path against the repository root, symlink spellings included.

  Args:
    asset_note: The document's path, absolute or already repo-relative.
    repo: Repository root the result is relative to.

  Returns:
    The repo-relative path. A caller mixing the repo's symlink alias and its real spelling
    (one side resolved, the other not) still gets the plain relative path.

  Raises:
    ValueError: The document lies outside the repository under both spellings.
  """
  # a relative note is already repo-relative
  if not asset_note.is_absolute():
    return asset_note

  # verbatim first, then the resolve retry — one side of the pair may carry the repo's
  # symlink alias while the other was resolved to the real spelling (e.g. an argparse
  # `--repo` resolved by the worker vs a `_target_file` payload written under the alias)
  try:
    return asset_note.relative_to(repo)
  except ValueError:
    return asset_note.resolve().relative_to(repo.resolve())


def load_settings(settings_root: Path) -> dict:
  """
  Read the `experts`, `routines` and `review` sections for a settings root as core sees them, overlay merged.

  Notes:
    - Core routes each section: the daemon-read sections `experts` and `routines` come from the checkout toplevel,
      and `review` from the nearest settings root `settings_root`.

  Args:
    settings_root: The nearest settings root of the document.

  Returns:
    Settings-shaped dict holding the merged `experts`, `routines` and `review` sections.

  Raises:
    RuntimeError: When a settings layer is not valid JSON, or no core CLI is resolvable.
  """

  # Decision: one reader of the merged view, core's `settings-get --scope merged` through `core_settings`,
  # replacing the module-local file reader — the local overlay is honoured and every reader sees the same values

  # the bot identities live in the same merged view core and the pump commit under; a broken
  # settings layer must fail the tick loudly (the error-ledger contract): returning `{}` here would
  # empty the bot-identity set and reclassify every system commit as an operator wake
  try:
    return _core_settings.read_merged_sections(settings_root, JobKey.EXPERTS, JobKey.ROUTINES, JobKey.REVIEW)
  except SettingsReadError as error:
    raise RuntimeError(
        UNPARSEABLE_SETTINGS_TEMPLATE.format(path = settings_root / Paths.CLAUDE_DIR, detail = error)
    ) from error


def collect_bot_emails(settings: dict) -> set[str]:
  """
  Collect every address a commit of the review system can be authored under.

  Every registered system identity counts, whatever review class a document belongs to.

  Args:
    settings: Parsed `lazy.settings.json` contents.

  Returns:
    Set of the non-empty `git_author.email` values of every registered expert and routine, every identity the
    plugin's own code commits under, and every non-empty string in the `review` section's optional
    `former_bot_emails` list.
  """

  # Domain(review.coordinator):
  # # Whose commit it is
  # The review system recognises its own commits by the author address alone. The addresses it
  # answers for are those of every registered expert and routine, plus every identity the review
  # plugin itself commits under, which always count: the review bot's own address and the
  # coordinator's shipped fallback address, used when its registered identity is incomplete.
  # A project may also list addresses that bots used before they were renamed or retired, so old
  # review commits in a document's history keep reading as the system's; with that list absent,
  # only the registered addresses and the plugin's own identities count.
  #
  # A subsystem whose address ends with a dot followed by one of these addresses counts as the
  # system's too. A commit's message never decides whose it is: a review phase trailer in the
  # message neither makes a commit the system's nor an operator's.

  emails: set[str] = set()

  # one loop over both registries, the entry shape (`git_author.email`) being identical in each; routines must be
  # included because a routine commits under its own `git_author`, and leaving it out would read its commits as
  # operator edits and wake this coordinator on every one
  for block in (JobKey.EXPERTS, JobKey.ROUTINES):
    for name, entry in settings.get(block, {}).items():
      # guard: the version sentinel and any malformed (non-dict) entry carry no email to collect
      if name == JobKey.VERSION or not isinstance(entry, dict):
        continue
      if email := (entry.get(JobKey.GIT_AUTHOR) or {}).get(JobKey.EMAIL, ""):
        emails.add(email)

  # every identity the plugin's own code commits under and the addresses bots committed under before a rename count
  # as well, so old review commits and the coordinator, finalize and submit commits never read as operator edits
  emails.update(BotIdentity.OWN_EMAILS)
  former = (settings.get(JobKey.REVIEW) or {}).get(FORMER_BOT_EMAILS_KEY) or []

  # guard: a former-address value that is not a list carries no address to collect
  if not isinstance(former, list):
    return emails

  # every non-empty string of the list is a former bot address
  emails.update(addr for addr in former if isinstance(addr, str) and addr)
  return emails


def collect_boundary_emails(settings: dict) -> set[str]:
  """
  Collect the author addresses whose commits bound the buried-edit scan window.

  A commit under one of these addresses marks a wake that already judged every older commit on the document.

  Args:
    settings: The parsed `lazy.settings.json` content.

  Returns:
    The review coordinator's own registered `git_author.email`, when its experts entry carries one, together with
    every identity the plugin's own code commits under.
  """
  # the coordinator's registered address, when its entry carries one, and every identity the plugin commits under
  entry = settings.get(JobKey.EXPERTS, {}).get(_COORDINATOR_EXPERT)
  author = entry.get(JobKey.GIT_AUTHOR) if isinstance(entry, dict) else None
  email = author.get(JobKey.EMAIL) if isinstance(author, dict) else None
  return { *BotIdentity.OWN_EMAILS, *([ email ] if isinstance(email, str) and email else []) }


def is_bot_email(email: str, bot_emails: set[str]) -> bool:
  """
  Return True when `email` is one of the given system addresses or a dotted-prefix subsystem of one.

  A dotted-prefix subsystem is a sender whose email ends with a dot followed by an address of the given set.

  Args:
    email: The commit's author email.
    bot_emails: System addresses to match against, either the system set from `collect_bot_emails` or the
      scan-boundary set from `collect_boundary_emails`.

  Returns:
    True when `email` is an address of the set or a dotted-prefix subsystem of one.
  """
  if email in bot_emails:
    return True
  return any(email.endswith(f".{bot}") for bot in bot_emails)


def _is_system_commit(item: dict, bot_emails: set[str]) -> bool:
  """
  Classify the git-watch item's own commit as system-authored or operator-authored.

  The commit's author address alone decides: it is a system commit exactly when the address is a system address,
  either exactly or as a dotted-prefix subsystem of one. The commit message is never read.

  Args:
    item: The git-watch `changed_files` item for this note.
    bot_emails: System addresses, from `collect_bot_emails`.

  Returns:
    True when the commit is system-authored, False when it is the operator's own edit.
  """
  # the author address alone decides; the commit message is never read for it
  return is_bot_email(item.get(_ITEM_AUTHOR_EMAIL, ""), bot_emails)


def _has_buried_operator_commit(repo: Path,
                                asset_note: Path,
                                item: dict,
                                *,
                                bot_emails: set[str],
                                last_seen: str | None,
                                boundary_emails: set[str]) -> bool:
  """
  Check whether an operator commit is buried between the start of the review window and the item's commit.

  Rescues an operator edit that a later bot commit on the same document shadowed within one
  watch window, since the git watch surfaces only the file's last-changing commit per tick.

  Args:
    repo: Repository root to walk file history in.
    asset_note: The reviewed document's path.
    item: The git-watch `changed_files` item for this note.
    bot_emails: System addresses, from `collect_bot_emails`.
    last_seen: The sidecar's `last_seen_sha` cursor, or None when the document has none: no
      invocation stamped one yet, or its review cycle was just finalized.
    boundary_emails: Addresses whose commits end the scan with no finding, from `collect_boundary_emails`.

  Returns:
    True when a commit strictly inside the scan window is operator-authored. The window ends at the
    first of the cursor, a commit under a boundary address, or the commit that turned the document's
    review on, whether or not there is a cursor. A cursor the history never reaches, or no cursor at
    all, leaves the review-opening commit as the window's lower bound. False when the scan reaches
    the window's end, a boundary commit, or the scan cap first.

  Raises:
    ValueError: If the document lies outside the repository.
  """

  # Domain(review.coordinator):
  # # Shadowed-wake rescue for a one-commit-per-tick watch
  # A file-level change watch hands the coordinator one item per document per wake: that document's
  # most recent commit. An earlier change is therefore shadowed whenever a later system commit lands
  # on the same document inside the same watch window, and the item alone cannot reveal it.
  # Two rescues close this blind spot.
  #
  # A document that is already active, still in its opening round, and has received neither a
  # main-writer contribution nor a tracked job fires its entry wake from its current state alone,
  # since the entry transition itself may have been shadowed.
  #
  # A buried operator edit is recovered by scanning the document's history from the current commit
  # back to the start of the window, newest first. Whose commit it is follows from the author
  # address alone; no commit message decides it. The first commit whose author address lies outside
  # the system set is the buried operator edit, even though the item points at a later system commit.
  #
  # The start of the window is the previous wake's cursor or the commit that turned the document's
  # review on, whichever the scan meets first. A document has no cursor when no earlier wake stamped
  # it, and also right after a review cycle is finalized, because finalizing drops the cursor so
  # that the next cycle begins without one. The scan runs in that case too. The commit that turned
  # the review on belongs to the entry wake, and nothing older belongs to the current review, so
  # reaching it ends the scan without a finding, with or without a cursor. A cursor the history
  # never reaches therefore leaves that commit as the bound.
  #
  # A commit by the coordinator's registered address or by any identity the review plugin itself
  # commits under ends the scan without a finding, since that wake already judged everything
  # older. Any other system commit is passed over, but it counts toward the commits examined.
  #
  # A commit explicitly marked as bookkeeping (the watch-skip trailer, compared case-insensitively)
  # is passed over and takes no place among the commits examined, so a long run of them cannot push
  # an operator edit out of the window.
  #
  # The scan gives up after a fixed number of commits examined, so an unusually deep window is
  # never walked in full.

  sha = item.get(_ITEM_SHA, "")

  # guard: no window to scan — no sha, or the item IS the cursor; with no cursor the scan runs down to a boundary
  if not sha or sha == last_seen:
    return False

  # walk the document's history from the item's commit down to the window's start, newest first
  in_window = False
  scanned = 0
  for record in _git_ops.read_history_for_file(repo, asset_note):
    # advance past everything newer than the item; its own commit is _is_system_commit's call
    if not in_window:
      in_window = record.sha == sha
      continue

    # reached the cursor — everything older was judged by an earlier invocation; no cursor never matches here
    if last_seen and record.sha == last_seen:
      return False

    # the newest commit by the coordinator or the review bot ends the scan: its wake counts as having judged the rest
    # limit: one coordinator commit per watch tick, else end the scan at a judged-sha trailer the coordinator writes
    if is_bot_email(record.author_email, boundary_emails):
      return False

    # a `Lazy-Watch: skip` commit is automated bookkeeping, never an operator edit, whoever authored it; it takes no
    # place among the commits examined, so a long run of them cannot push an operator edit out of the window
    if Trailer.WATCH_SKIP in [ val.lower() for val in _git_ops.parse_trailer_values(record.body, Trailer.WATCH) ]:
      continue
    scanned += 1

    # guard: window implausibly deep — stop rather than walk unbounded history
    if scanned > _WINDOW_SCAN_CAP:
      return False

    # the commit that opened the review starts the window when no cursor is met first: that commit is the entry
    # wake's, and nothing older belongs to this review
    if _is_review_opening(repo, asset_note, record.sha):
      return False

    # a commit under an address outside the system set inside the window is the buried operator edit
    if not is_bot_email(record.author_email, bot_emails):
      return True
  return False


def list_operator_parts(repo: Path, note: Path, settings: dict, *, since: str | None = None) -> list[Path]:
  """
  List the parts of a document the operator changed since the review last answered.

  Args:
    repo: Repository root.
    note: The document under review.
    settings: Settings-shaped dict with the `experts`, `routines` and `review` sections.
    since: A commit whose own and older changes are not looked at, or None for none.

  Returns:
    The parts the operator committed to or left with uncommitted changes, sorted; empty for a document without
    parts. When `since` is None and the review never committed on the document or its parts, only uncommitted
    changes count.

  Raises:
    GitOpsError: When the history or the status cannot be read.
    OSError: When a part cannot be listed, or git cannot be launched.
  """
  parts = { _parts.fold_name(part.relative_to(repo).as_posix()): part for part in _parts.list_parts(note) }

  # guard: a document without parts
  if not parts:
    return []

  # Domain(review.operator-text):
  # # An operator's edit of a part belongs to the document's review
  # The review runs on the document and covers its parts. What the operator changes in a part counts as the
  # operator's turn in that one review, from the review's newest own change of the document or of any of its parts
  # on. Changes by the system and changes marked as bookkeeping do not count.

  # newest first, down to the review's own newest commit, which answered everything older
  bot_emails, boundary = collect_bot_emails(settings), collect_boundary_emails(settings)
  found: set[str] = set()
  is_bounded = since is not None
  own = { _parts.fold_name(note.relative_to(repo).as_posix()), *parts }
  for email, body, listed in _git_ops.read_changes(repo, [ note.parent ], since):
    names = { _parts.fold_name(name) for name in listed } & own

    # guard: the commit changed only other files of the document's folder
    if not names:
      continue
    if is_bot_email(email, boundary):
      is_bounded = True
      break
    marks = [ mark.lower() for mark in _git_ops.parse_trailer_values(body, Trailer.WATCH) ]
    if not is_bot_email(email, bot_emails) and Trailer.WATCH_SKIP not in marks:
      found |= names & parts.keys()

  # a history no answer of the review bounds holds nothing but what the review has yet to open on
  found = found if is_bounded else set()
  dirty = { _parts.fold_name(name) for name in _git_ops.read_status(repo, list(parts.values())) }
  return sorted(parts[name] for name in found | dirty & parts.keys())


def _is_review_opening(repo: Path, asset_note: Path, sha: str) -> bool:
  """
  Report whether the commit turned the document's review on.

  Args:
    repo: Repository root to read blobs in.
    asset_note: The reviewed document's path.
    sha: The commit to judge.

  Returns:
    True when the document carries an active review after the commit and did not before it.

  Raises:
    ValueError: If the document lies outside the repository.
  """
  # both sides of the commit, the parent side empty when the commit created the document
  rel = _to_repo_rel(asset_note, repo).as_posix()
  after = _read_blob_at(repo, sha, rel)
  before = _read_blob(repo, sha, rel)

  # only the off-to-on transition marks the opening commit; a commit inside an open review is not one
  return _is_review_active(after or "") and not _is_review_active(before or "")


def _is_review_active(text: str) -> bool:
  """
  Report whether a document text carries an active review.

  Args:
    text: The document text, empty when the document did not exist.

  Returns:
    True when the text's frontmatter marks the review active.
  """
  # waiver: 'frontmatter' is review_note_ops.build_report's own wire-shape key (module docstring), not a
  # keys.py-promoted constant
  return _note_ops.build_report(text)["frontmatter"].get(ReviewKey.ACTIVE) is True


def _has_fresh_tick(blob_text: str, current_text: str) -> bool:
  """
  Report whether a ticked option line appeared between the pre-commit blob and the current text.

  Args:
    blob_text: The document's text at the commit's parent revision, empty when unavailable.
    current_text: The document's current on-disk text.

  Returns:
    True when the current text carries at least one ticked `- [x]` callout line the blob did not
    (code fences stripped from both sides); False otherwise.
  """

  # Domain(review.markup):
  # # Fresh operator tick as an authorship signal
  # A ticked option line inside a callout is always an operator's own action; nothing else in
  # the review workflow ever ticks a box, by system invariant. When a ticked option appears in
  # a document's text that was not ticked in the prior revision, that transition alone proves
  # an operator touched the document — even when the surrounding revision otherwise carries a
  # system identity, since an operator's tick and a system-made change can land together
  # whenever both reach the same document in the same window. The review workflow treats this
  # transition as an operator interaction regardless of whose identity is on the surrounding
  # revision. A tick-shaped line that appears inside a code fence is inert example content and
  # never counts as a live tick.

  # collect each side's ticked lines once, so the transition is a plain set difference
  # limit: set comparison of whole lines, a second identical tick line added elsewhere is
  # invisible; per-callout block diffing if a real document ever carries duplicate tick lines
  def collect_ticked_lines(text: str) -> set[str]:
    return {
        line.rstrip()
        for line in _parser.strip_code_fences(text).splitlines()
        if _TICKED_LINE_RE.match(line)
    }

  # a tick present now and absent before the commit is the transition this probe exists to see
  return bool(collect_ticked_lines(current_text) - collect_ticked_lines(blob_text))


# -------------------------------------------------------------- coordinator-job liveness


def _coordinator_job_id(markers: dict) -> str:
  """
  Read the document's tracked coordinator job id.

  Args:
    markers: The document's runtime marker entry, as the dispatch decision read it.

  Returns:
    The tracked job id, or an empty string when no job is recorded.
  """
  raw = markers.get(JobMarker.COORDINATOR_JOB)

  # guard: a cleared (or never-written) marker records no job
  if not isinstance(raw, str):
    return ""
  return raw.strip()


def is_job_live(repo: Path, job_id: str) -> bool:
  """
  Report whether the coordinator job bundle named by `job_id` is still running.

  Args:
    repo: Repository root holding `.experts/.jobs/`.
    job_id: The job id read off the sidecar's `coordinator_job` marker.

  Returns:
    True while the bundle exists and carries no terminal marker; False once it is DONE, DEAD,
    CANCELLED, or gone from disk entirely.
  """
  jdir = repo / JobFile.EXPERTS_DIR / JobFile.JOBS_DIR / _COORDINATOR_EXPERT / job_id

  # guard: no bundle on disk — a job that left no trace is not one this document waits on
  if not jdir.is_dir():
    return False
  return not any((jdir / marker).is_file() for marker in _TERMINAL_MARKERS)


def query_live_coordinator(repo: Path, asset_note: Path) -> bool:
  """
  Report whether a still-running coordinator job owns the document.

  Lets a caller leave finished work waiting instead of raising a wake while a coordinator job is still working on the
  document.

  Guarantees:
    - A failed lookup is never read as "no coordinator": a marker store that exists but cannot be read, or reads but
      is no store, raises `OSError` instead of answering False.
    - The check writes nothing, so a marker naming a finished bundle is left in place for the dispatch to clear.

  Args:
    repo: Repository root holding the sidecar and `.experts/.jobs/`.
    asset_note: The reviewed document's path.

  Returns:
    True while the document's tracked coordinator job is live; False when none is tracked or the tracked one is
    finished, dead, cancelled or gone.

  Raises:
    OSError: When the marker store exists but cannot be read, or reads but is no store.
  """

  # Contract:
  # A failed lookup is NEVER read as "no coordinator": a marker store that exists but cannot be read, or reads but is
  # no store, raises `OSError` instead of answering False. The check writes nothing, so a marker naming a finished
  # bundle is left for the dispatch to clear.

  # the checked reader raises on a sidecar it cannot read, instead of reading it as "nothing tracked"
  tracked_job = _coordinator_job_id(_job_markers.read_checked(repo, asset_note))
  return bool(tracked_job) and is_job_live(repo, tracked_job)


# ------------------------------------------------------------------------- pre-commit blob


def _read_blob(repo: Path, sha: str, path: str) -> str | None:
  """
  Read the file's pre-commit content — its blob at `sha`'s parent.

  Args:
    repo: Repository root to run `git` in.
    sha: The git-watch item's own commit sha.
    path: The item's repo-relative file path.

  Returns:
    The blob text, or None when there is no parent commit (the file's first-ever commit) or
    either argument is missing.
  """
  # guard: nothing to diff against without both fields
  if not sha or not path:
    return None

  # the parent revision's blob; a failed show means the file has no parent version
  result = subprocess.run(
      [ "git", "show", f"{sha}^:{path}" ],
      cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )
  return result.stdout if result.returncode == 0 else None


def _read_blob_at(repo: Path, sha: str, path: str) -> str | None:
  """
  Read the file's content as the commit left it.

  Args:
    repo: Repository root to run `git` in.
    sha: The commit to read the file at.
    path: The file's repo-relative path.

  Returns:
    The blob text, or None when the file does not exist at that commit.
  """
  # the commit's own blob; a failed show means the file is absent there
  result = subprocess.run(
      [ "git", "show", f"{sha}:{path}" ],
      cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )
  return result.stdout if result.returncode == 0 else None


# --------------------------------------------------------------------------- trigger resolution


def _resolve_trigger(current_report: dict,
                     blob_report: dict,
                     *,
                     is_operator_edit: bool,
                     markers: dict,
                     command_open: bool) -> str | None:
  """
  Resolve which of the four wake triggers fired this tick, in check order.

  Args:
    current_report: `review_note_ops.build_report` of the document's current text.
    blob_report: `review_note_ops.build_report` of the document's pre-commit blob (an empty report
      when there was no parent commit).
    is_operator_edit: Whether the git-watch item's own commit is operator-authored.
    markers: The document's runtime marker entry, as the dispatch decision read it.
    command_open: Whether the document's current text holds an open operator command, as
      `review_note_ops.has_open_command` reads it.

  Returns:
    A `_Trigger` token, or None when nothing wakes the coordinator this tick.
  """

  # Domain(review.coordinator):
  # # Wake-trigger priority order
  # A coordinator wake evaluates four possible triggers in a fixed order, and the first one
  # that fires is the only one acted on this wake: a document entering review, an expert job
  # landing its result, an operator command left in the document, then any other operator
  # edit. The command trigger is checked ahead of the general operator-edit trigger on
  # purpose — a command is itself delivered by an operator commit, so checking edits first
  # would consume the wake as a plain edit and the command would never be seen.

  # waiver: 'frontmatter' is review_note_ops.build_report's own wire-shape key (module docstring), not a
  # keys.py-promoted constant
  current_fm, blob_fm = current_report["frontmatter"], blob_report["frontmatter"]

  # 1. review-entry — blob has review_active absent/false, current has it true; any author
  if current_fm.get(ReviewKey.ACTIVE) is True and blob_fm.get(ReviewKey.ACTIVE) is not True:
    return _Trigger.REVIEW_ENTRY

  # 1b. review-entry, state fallback — the entry transition can be shadowed when a later bot
  # commit touches the same file inside one watch window (the item then diffs against a blob
  # that is already active). A document that is active, entry-shaped (round 1, no main writer
  # has spoken), and tracked by nothing in the sidecar has never had its entry wake — fire it
  # from state alone. The entry wake's own writer dispatch stamps `active_job`, so a handled
  # entry never re-fires here.
  if (current_fm.get(ReviewKey.ACTIVE) is True
      and current_fm.get(ReviewKey.ROUND) == 1
      # the frontmatter reader keeps the bracketed list raw, so empty is "", "[]", or absent
      and str(current_fm.get(ReviewKey.MAIN_DONE) or "").strip() in ("", "[]")
      and not markers.get(JobMarker.COORDINATOR_JOB)
      and not markers.get(JobMarker.ACTIVE_JOB)
      and not markers.get(JobMarker.PENDING_WAKE)):
    return _Trigger.REVIEW_ENTRY

  # 2. job-done — the postman raised the pending wake when it landed the payload. The commit
  # carrying that payload is this very git item, and its author is a registered bot, so the
  # sidecar flag rather than the commit's identity is what makes the wake visible here.
  if markers.get(JobMarker.PENDING_WAKE) == JobMarker.JOB_DONE:
    return _Trigger.JOB_DONE

  # 3. command — an open operator command outside code fences and foreign protected sections, as
  # `review_note_ops.has_open_command` reads it. Checked BEFORE operator-edit: the
  # callout is itself delivered by an operator commit, so the edit trigger would otherwise shadow
  # this one on the very wake that carries the command (found live in an end-to-end review run).
  if command_open:
    return _Trigger.COMMAND

  # 4. operator-edit — the commit's author address is outside the system set; a ticked
  # question option arrives exactly this way, and the coordinator reads the tick from the report
  if is_operator_edit:
    return _Trigger.OPERATOR_EDIT

  # none of the four triggers fired this tick
  return None


# --------------------------------------------------------------------------------- core dispatch


def core_dispatch_job(repo: Path, bundle: dict) -> dict:
  """
  Queue a new review job, coordinator or writer, via the `lazycortex-core dispatch-job` CLI.

  The sole inter-plugin contract this module uses (`dev.plugin-boundaries.md` § 1c) — JSON in
  via stdin, JSON out via stdout, no Python import of a sibling plugin's module.

  Guarantees:
    - Every queued job's payload carries the review ownership mark, whatever payload the caller supplied, so the
      collector can tell this plugin's jobs from those of another plugin.

  Args:
    repo: Repository root, exported as `LAZY_REPO_ROOT` for the CLI's own settings resolution.
    bundle: The job-bundle wire body (`expert` / `payload` / `source` / `dedup_key` / `protocols`). It is sent
      with the review ownership mark added to its payload; the caller's dict itself is not mutated.

  Returns:
    Parsed JSON response dict from the CLI's stdout.

  Raises:
    RuntimeError: When the CLI can't be resolved or exits non-zero, whatever bytes it printed.
    OSError: When the CLI cannot be launched.
    ValueError: When the CLI exited 0 and its stdout is not UTF-8 text or not JSON.
  """

  # Contract:
  # Every job queued through this function carries the review ownership mark in its payload,
  # whatever payload the caller supplied; the collector relies on it to tell this plugin's jobs
  # from another plugin's.

  # every job this plugin queues carries its ownership mark, so the collector tells it from a job of another
  # plugin that lists the same protocols
  bundle = { **bundle, JobKey.PAYLOAD: { **(bundle.get(JobKey.PAYLOAD) or {}), JobKey.REVIEW_JOB: True } }

  # the output is taken as bytes, so the exit code is read before anything the CLI printed is decoded
  env = os.environ.copy()
  env[EnvVar.LAZY_REPO_ROOT] = str(repo)
  proc = subprocess.run(
      [ sys.executable, str(_git_ops.require_core_cli(repo)), CoreCommand.DISPATCH_JOB ],
      input = json.dumps(bundle).encode("utf-8"), capture_output = True, env = env, check = False,
  )

  # guard: the CLI call itself failed, whatever bytes it printed — surface stdout/stderr for diagnosis
  if proc.returncode != 0:
    raise RuntimeError(
        f"lazycortex-core {CoreCommand.DISPATCH_JOB} exit={proc.returncode} "
        f"stdout={proc.stdout.decode('utf-8', errors = 'replace')!r} "
        f"stderr={proc.stderr.decode('utf-8', errors = 'replace')!r}"
    )

  # the CLI reported success; an answer that is not UTF-8 text or not JSON is refused as a value error
  return json.loads(proc.stdout.decode("utf-8"))


# ------------------------------------------------------------------------------------- worker


def dispatch_coordinator(
    repo: Path, asset_note: Path, item: dict, *, settle: Callable[[Path, Path, str, dict], dict] | None = None,
    part: Path | None = None,
) -> dict:
  """
  Dispatch a coordinator job for one document when its wake trigger fires.

  Guarantees:
    - At most one coordinator job runs per document: a `coordinator_job` marker naming a bundle
      that is still running blocks a new dispatch, while one naming a finished, dead, cancelled,
      or vanished bundle is cleared before the trigger is resolved.
    - The decision NEVER reads a failed lookup as "no job is running": when the marker store exists but cannot be
      read, or reads but is no store (not UTF-8 text, not valid JSON, not a JSON object), the wake is refused before
      anything is queued; the `OSError` propagates, the core dispatch is not called and nothing is written.
    - The document's `last_seen_sha` cursor is stamped only by a call that passes the live-bundle check and returns
      normally, with the item's commit sha when the item carries one; an item with no sha stamps nothing. A silent
      skip on a live coordinator job, a marker store that cannot be read or is no store, and a call that raises leave
      it unstamped, so a commit arriving while a coordinator job is live stays inside the next call's window scan.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    item: The git-watch `changed_files` item that woke this tick (`path`, `status`, `sha`,
      `author_name`, `author_email`).
    settle: Asked first on an `operator-edit` or `review-entry` wake with the repository, the document, the
      trigger and the loaded settings; a record whose `path` is `mechanical` ends the wake with no coordinator job.
    part: The document's part the item names, or None when the item names the document itself.

  Returns:
    `{"action": "noop"}` when nothing wakes the coordinator or a live job is already tracked;
    `{"action": "mechanical", "trigger", "case", "sha"}` when the settle made the move itself; or
    `{"action": "dispatched", "trigger", "job_id"}` on a fresh dispatch.

  Raises:
    RuntimeError: When a settings layer is not valid JSON, or when the `lazycortex-core` CLI
      cannot be resolved or its dispatch call exits non-zero.
    OSError: When the marker store exists but cannot be read or reads but is no store, the `lazycortex-core` CLI
      cannot be launched, a marker write fails, or a part of the document cannot be read.
    ValueError: When the queue call's answer cannot be read.
    GitOpsError: When the history of the document's parts cannot be read.
  """

  # Contract:
  # At most one coordinator job runs per document: a `coordinator_job` marker naming a bundle
  # that is still running blocks a new dispatch, while one naming a finished, dead, cancelled,
  # or vanished bundle is cleared before the trigger is resolved. The decision NEVER reads a failed lookup as
  # "no job is running": when the marker store exists but cannot be read, or reads but is no store (not UTF-8 text,
  # not valid JSON, not a JSON object), the wake is refused before anything is queued; the `OSError` propagates, the
  # core dispatch is not called and nothing is written.
  # The `last_seen_sha` cursor is stamped only by a call that passes the live-bundle check and returns normally, with
  # the item's commit sha when the item carries one; an item with no sha stamps nothing. A silent skip on a live
  # coordinator job, a marker store that cannot be read or is no store, and a call that raises leave it unstamped, so
  # a commit arriving while a coordinator job is live stays inside the next call's window scan.

  result = _resolve_and_dispatch(repo, asset_note, item, settle, part = part)

  # the silent skip on a live coordinator job judged nothing, so its commit stays inside the next call's window
  if result.pop(_HELD_BY_LIVE_JOB, False):
    return result

  # stamp the cursor last, so this invocation's own window scan used the previous value
  if sha := item.get(_ITEM_SHA, ""):
    _job_markers.update(repo, asset_note, { JobMarker.LAST_SEEN_SHA: sha })
  return result


def _resolve_and_dispatch(
    repo: Path, asset_note: Path, item: dict, settle: Callable[[Path, Path, str, dict], dict] | None = None,
    *, part: Path | None = None,
) -> dict:
  """
  Dispatch a coordinator job for one document's git-watch item when its wake trigger fires.

  Notes:
    - A `coordinator_job` marker naming a still-running bundle blocks a new dispatch; one naming a
      finished, dead, cancelled, or vanished bundle is cleared before the trigger is resolved.
    - Clearing a stale job marker and stamping a fresh dispatch never touch the document itself,
      so neither action costs a commit.
    - A marker store that exists but cannot be read, or reads but is no store, refuses the wake before anything is
      queued or cleared.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    item: The git-watch `changed_files` item that woke this tick (`path`, `status`, `sha`,
      `author_name`, `author_email`).
    settle: Asked first on an `operator-edit` or `review-entry` wake, or `None`.
    part: The document's part the item names, or None when the item names the document itself.

  Returns:
    `{"action": "noop"}` when nothing wakes the coordinator or a live job is already tracked;
    `{"action": "mechanical", "trigger", "case", "sha"}` when the settle made the move itself; or
    `{"action": "dispatched", "trigger", "job_id"}` on a fresh dispatch. The noop for a live tracked job also carries
    an internal flag (`_HELD_BY_LIVE_JOB`) that the caller drops before returning.

  Raises:
    RuntimeError: When a settings layer is not valid JSON, or when the `lazycortex-core` CLI
      cannot be resolved or its dispatch call exits non-zero.
    OSError: When the marker store exists but cannot be read or reads but is no store, the `lazycortex-core` CLI
      cannot be launched, a marker write fails, or a part of the document cannot be read.
    ValueError: When the queue call's answer cannot be read.
    GitOpsError: When the history of the document's parts cannot be read.
  """

  # the decision reads the markers through the checked reader: a sidecar that cannot be read refuses the wake
  # here, before anything is queued, instead of reading as "no job running"
  markers = _job_markers.read_checked(repo, asset_note)

  # one active coordinator job per document — but only while that job is genuinely live. A marker
  # left behind by a job that finished, died, or was cancelled is cleared here and this same
  # invocation falls through to trigger resolution, so a dead job can never brick the document.
  tracked_job = _coordinator_job_id(markers)
  if tracked_job:
    # a still-running bundle keeps its turn — the turn belongs to it and no trigger is read
    if is_job_live(repo, tracked_job):
      return { "action": "noop", _HELD_BY_LIVE_JOB: True }
    markers = _job_markers.update(repo, asset_note, { JobMarker.COORDINATOR_JOB: None })

  # the document's current text and its structural report, the state every trigger is judged on
  current_text = asset_note.read_text(encoding = "utf-8")
  current_report = _note_ops.build_report(current_text, markers)

  # guard: the document is not under review and nothing is waiting to land on it — no trigger
  # can legitimately fire, so the wake ends here before any settings read or blob fetch
  if not _is_under_review(current_report, markers):
    return { "action": "noop" }

  # the changed file, the document or its part, as it stood before the woken commit, for the fresh-tick comparison
  blob_text = _read_blob(repo, item.get(_ITEM_SHA, ""), item.get(_ITEM_PATH, ""))
  changed_text = current_text if part is None else part.read_text(encoding = "utf-8")
  parts = _note_ops.list_part_states(asset_note)
  last_seen = markers.get(JobMarker.LAST_SEEN_SHA)

  # a fresh tick is an operator gesture whoever committed it — bots never tick, so a tick
  # transition overrides the author-based suppression exactly like a review_result transition;
  # an operator commit buried under a later bot commit in the same watch window is rescued by
  # the cursor-bounded window scan
  settings = load_settings(_core_settings.query_settings_root_for(asset_note))
  bot_emails = collect_bot_emails(settings)
  is_operator_edit = (
      not _is_system_commit(item, bot_emails)
      or _has_fresh_tick(blob_text or "", changed_text)
      or (part is None and _has_buried_operator_commit(
          repo, asset_note, item, bot_emails = bot_emails,
          # the cursor may be a commit of a part, which the document's own history does not hold
          last_seen = _find_own_cursor(repo, asset_note, last_seen) if parts else last_seen,
          boundary_emails = collect_boundary_emails(settings),
      ))
      or (bool(parts)
          and bool(list_operator_parts(repo, asset_note, settings, since = last_seen)))
  )

  # the pre-commit blob's report, against which the review-entry transition is judged; an edit of a part changes
  # nothing in the document, so it is never the document's entry
  blob_report = _note_ops.build_report(blob_text or "") if part is None else current_report

  # check the four triggers in order; the first that fires wins. An open command is read the way `strip-command`
  # reads it, so a command the coordinator cannot remove never wakes it
  trigger = _resolve_trigger(
      current_report, blob_report, is_operator_edit = is_operator_edit, markers = markers,
      command_open = _note_ops.has_open_command(current_text) or any(state.has_command for state in parts),
  )

  # nothing wakes the coordinator this tick
  if trigger is None:
    return { "action": "noop" }

  # an operator's gesture or a fresh entry may be a move the watch worker makes itself
  if settle is not None and trigger in _SETTLED_TRIGGERS:
    if (moved := _settle_wake(settle, repo, asset_note, trigger, settings)) is not None:
      return moved

  # dispatch through the shared tail so the direct job-done path and this git path stay one shape
  dedup_key = f"{item.get(_ITEM_PATH, asset_note.name)}:{item.get(_ITEM_SHA, '')}"
  return _dispatch(repo, asset_note, trigger, dedup_key)


def _find_own_cursor(repo: Path, asset_note: Path, last_seen: str | None) -> str | None:
  """
  Find the document's own newest commit at or before the wake cursor.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    last_seen: The cursor, a commit of the document or of one of its parts, or None.

  Returns:
    The commit; None when there is no cursor.
  """
  # guard: no cursor bounds nothing
  if last_seen is None:
    return None
  rel = _to_repo_rel(asset_note, repo).as_posix()
  return str(_rekey_path_item(repo, { _ITEM_SHA: last_seen }, rel).get(_ITEM_SHA) or last_seen)


def _settle_wake(settle: Callable[[Path, Path, str, dict], dict], repo: Path, asset_note: Path, trigger: str,
                 settings: dict) -> dict | None:
  """
  Ask the settle whether it made the wake's move itself.

  Notes:
    - Traces the failure on stderr and reports it to the error ledger for the document when the settle raises.
    - A settle that answers closes an earlier such incident of the document.

  Args:
    settle: The caller's settle.
    repo: Repository root.
    asset_note: The reviewed document's path.
    trigger: The wake trigger, `operator-edit` or `review-entry`.
    settings: The loaded settings.

  Returns:
    `{"action": "mechanical", "trigger", "case", "sha"}` when the settle made the move; `None` when the move is
    the coordinator's, including when the settle raised.
  """

  # Domain(review.coordinator):
  # # Mechanical moves are offered before the coordinator wakes
  # When the operator edits a document under review, or a document enters review, the wake is first offered to the
  # mechanical path, which makes the move itself when no judgement is needed. Only when it makes no move does the
  # coordinator get its turn. A mechanical path that fails never costs the wake: the coordinator is woken as if the
  # path had declined.

  # the settle is caller code: whatever it raises, the coordinator still gets its turn, and the failure reaches the
  # error ledger
  incident = _error_report.build_incident(PluginErrorIncident.SETTLE, repo, asset_note)
  try:
    record = settle(repo, asset_note, trigger, settings)
  # waiver: the settle is caller code that may raise anything; a failed settle must never cost the coordinator's turn
  except Exception as error:  # pylint: disable=broad-exception-caught
    detail = f"settle failed on {asset_note}: {type(error).__name__}: {error}"
    sys.stderr.write(f"coordinator-dispatch: {detail}\n")
    _error_report.report_marked_warning(repo, cause = PluginErrorCause.SETTLE_FAILED, incident = incident,
                                        detail = detail)
    return None

  # a settle that ran to its answer closes the incident an earlier failure on the document opened
  _error_report.resolve_marked(repo, incident)

  # guard: any record but a mechanical move leaves the wake to the coordinator
  if record.get(_SETTLE_PATH) != _SETTLE_MECHANICAL:
    return None
  return {
      "action": _SETTLE_MECHANICAL, "trigger": trigger,
      "case": record.get(_SETTLE_CASE), "sha": record.get(_SETTLE_SHA),
  }


def _is_under_review(current_report: dict, markers: dict) -> bool:
  """
  Decide whether a document is the coordinator's business at all this wake.

  Args:
    current_report: The document's structural report, as `review_note_ops.build_report` returns it.
    markers: The document's runtime marker entry, as the dispatch decision read it.

  Returns:
    True when the document carries an active review, or when a landed expert payload is
    waiting to be picked up; False otherwise.
  """

  # Domain(review.coordinator):
  # # A wake belongs to a document that is actually in review
  # The coordinator watches a whole tree of documents and is woken by commits touching any of
  # them, so the first question of every wake is whether this document is in review at all. A
  # document that is not, and has no expert result waiting to land on it, has no move the
  # coordinator could make — every one of its wake triggers presupposes an open review. Asking
  # the question here rather than trusting the watch to have asked it is what keeps the cost of
  # a mistake in the watch's configuration bounded: the wake ends in one cheap read instead of
  # becoming a full coordinator turn for every document an operator happens to edit.

  # an expert payload landed by the postman is picked up even as the review closes around it
  # waiver: 'frontmatter' is review_note_ops.build_report's own wire-shape key (module docstring), not a
  # keys.py-promoted constant
  return (current_report.get("frontmatter") or {}).get(ReviewKey.ACTIVE) is True or bool(
      markers.get(JobMarker.PENDING_WAKE))


def _dispatch(repo: Path,
              asset_note: Path,
              trigger: str,
              dedup_key: str,
              *,
              retry_of: str | None = None,
              landing: dict | None = None) -> dict:
  """
  Queue one coordinator job for `asset_note` and stamp the runtime marker.

  The queued job carries the common coordinator playbook, the playbook slice the wake's trigger needs when it has
  one, and the landing playbook when the wake carries a `landing`.

  The job names the note by path only and adds the note's `parse-note` structural report, which the runtime computes
  when it claims the job. The runtime hands the expert as text those playbooks and that report; the
  dispatcher-callouts protocol is handed over by name.

  Notes:
    - Stamps the `coordinator_job` marker with the queued job; for a `job-done` trigger the same write consumes the
      pending wake, so one landed payload wakes one coordinator job.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    trigger: The `_Trigger` token this wake carries.
    dedup_key: Caller-built dedup key for the core queue.
    retry_of: The id of the failed coordinator job this one replaces, carried in the payload; `None` for a first
      dispatch.
    landing: The landing the postman already made and committed for this wake, carried in the payload under
      `landing`; `None` for a wake without one, whose payload then has no `landing` key.

  Returns:
    `{"action": "dispatched", "trigger", "job_id"}`.

  Raises:
    RuntimeError: When the `lazycortex-core` CLI cannot be resolved or its dispatch call exits non-zero; a pending
      `job-done` wake is then left raised.
    OSError: When the `lazycortex-core` CLI cannot be launched, or the marker cannot be written once the job is
      queued; a pending `job-done` wake is then left raised.
    ValueError: When the document lies outside the repository, before anything is queued, or when the queue call's
      answer cannot be read; a pending `job-done` wake is then left raised.
  """
  # assemble and queue the coordinator job's wire bundle
  note_rel = _to_repo_rel(asset_note, repo).as_posix()
  bundle = {
      JobKey.EXPERT: _COORDINATOR_EXPERT,
      JobKey.PAYLOAD: {
          JobKey.TARGET_FILE: str(asset_note), PAYLOAD_TRIGGER: trigger,
          **({ RETRY_OF: retry_of } if retry_of else {}),
          **({ JobKey.LANDING: landing } if landing is not None else {}),
      },
      # the note is named, never copied or embedded: the pump checks it at claim and the doctor sees it vanish
      JobKey.SOURCE: [ { JobKey.PATH: note_rel } ],
      # the note's structural report, computed at claim and handed over as text in the first message
      JobKey.CONTEXT: [ { JobKey.PATH: _PARSE_NOTE_INPUT, _LINK_COMMAND: [ *_PARSE_NOTE_COMMAND, note_rel ] } ],
      JobKey.DEDUP_KEY: dedup_key,

      # Domain(review.coordinator):
      # # Playbooks a coordinator job carries
      # A coordinator job is always handed three things: the common playbook, the markdown shapes of the
      # operator's channel, and the playbook slice its trigger alone needs. The opening rules are the slice of a
      # review entry, the command chapter the slice of a command wake. A job-done or operator-edit job has no
      # slice of its own and is handed the common playbook and the markdown shapes alone.
      # The one exception is the landing slice. When the wake's request carries a landing, the finished work was
      # already landed and committed before the coordinator was woken, and the wake tells the coordinator so; such
      # a job is handed the landing slice up front, beside the common playbook, the markdown shapes and the
      # trigger's own slice, and only then. A wake without a landing is handed the common playbook, the markdown
      # shapes and its trigger's own slice, and nothing else.
      # The report slice and the dispatch reference are never handed over up front, and neither is the landing
      # slice on a wake that carries no landing; the coordinator reads them on demand when a condition the common
      # playbook names calls for them.
      # The common playbook, the trigger's slice, the landing slice when it applies and the structural report of
      # the document under review, taken when the job starts, are handed to the coordinator as text in its first
      # message. The document itself is handed by name only: the coordinator reads its body when a decision turns on
      # what it says. The markdown shapes of the operator's channel are handed by name: the coordinator reads them
      # before it writes its first block.

      # the common playbook, the channel's markdown part and the trigger's own slice, plus the landing playbook
      # when the wake carries a landing, folded into the job's config.json on top of whatever the daemon already
      # unions in from the routine registration
      # (`dev.plugin-boundaries.md` § 1c)
      JobKey.PROTOCOLS: [
          ref if ref in _NAMED_PROTOCOLS else { _LINK_REF: ref, _LINK_EMBED: True }
          for ref in (
              *_TRIGGER_PROTOCOLS.get(trigger, _COMMON_PROTOCOLS),
              *([ ReviewProtocol.LANDING_PLAYBOOK ] if landing is not None else []),
          )
      ],
  }

  # a stop asked for while the job is queued waits for its marker, so a queued job is never left untracked
  with TerminationHold.hold():
    job_id = str(core_dispatch_job(repo, bundle).get(JobKey.JOB_ID, ""))

    # stamp the dedup marker in runtime state — no document write, so no commit and nothing an
    # operator editing the document can break; the same write consumes the pending wake, so the same
    # landed payload cannot wake a second coordinator job. A wake the entry trigger preempted keeps its
    # flag and fires on a later tick instead.
    changes: dict[str, str | None] = { JobMarker.COORDINATOR_JOB: job_id }
    if trigger == _Trigger.JOB_DONE:
      changes[JobMarker.PENDING_WAKE] = None
    _job_markers.update(repo, asset_note, changes)
  return { "action": "dispatched", "trigger": trigger, "job_id": job_id }


def dispatch_retry(repo: Path,
                   asset_note: Path,
                   trigger: str,
                   failed_job: str,
                   *,
                   landing: dict | None = None) -> dict:
  """
  Queue a coordinator job again in place of one that ended without a result.

  Guarantees:
    - The queued job's payload names the failed job under `retry_of`, so a later sweep can tell a replacement from a
      first dispatch and never replaces the same job twice.
    - No second coordinator job is queued while a live one owns the document: the call returns
      `{"action": "noop"}` and queues nothing.
    - A `landing` given to the call travels verbatim in the replacement's payload under `landing`, beside `retry_of`,
      and the replacement is handed the landing playbook; without `landing` the payload has no `landing` key and the
      playbooks are exactly those of the trigger. The retry path reads that key from a failed job's request to hand
      the same landing on.

  Notes:
    - Reads the document's marker store to look for a live coordinator job before anything is queued.
    - Queues the replacement job through the `lazycortex-core` CLI.
    - Writes the document's `coordinator_job` marker with the new job id once the job is queued; no document
      write and no commit happens.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    trigger: The wake trigger the failed job carried.
    failed_job: The id of the failed coordinator job, carried in the new job's payload under `retry_of`.
    landing: The landing the failed job's request held, carried in the new job's payload beside `retry_of` so the
      retry sees what the first attempt saw; `None` when the failed job carried none, and the payload then has no
      `landing` key.

  Returns:
    `{"action": "noop"}` when a live coordinator job already owns the document, else
    `{"action": "dispatched", "trigger", "job_id"}`.

  Raises:
    RuntimeError: When the `lazycortex-core` CLI cannot be resolved or its dispatch call exits non-zero.
    OSError: When the marker store cannot be read to look for a live coordinator, the `lazycortex-core` CLI cannot
      be launched, or the marker cannot be written once the job is queued.
    ValueError: When the document lies outside the repository or the queue call's answer cannot be read.
  """

  # Contract:
  # The queued job's payload MUST name the failed job under `retry_of`; callers read that key to tell a
  # replacement from a first dispatch and to never replace the same failed job twice.

  # Contract:
  # A retry NEVER queues a second coordinator job while a live one owns the document: it returns
  # `{"action": "noop"}` and queues nothing.

  # Contract:
  # A `landing` given to the call travels verbatim in the replacement job's request payload under `landing`,
  # beside `retry_of`, and the replacement is handed the landing playbook; a call without `landing` queues a
  # replacement whose payload has no `landing` key and whose playbooks are exactly those of its trigger. The retry
  # path reads that key from a failed job's request to hand the same landing on, so a replacement sees what the
  # first attempt saw.

  # guard: a live coordinator job already owns the document; at most one runs per document
  if query_live_coordinator(repo, asset_note):
    return { "action": "noop" }

  # one queued replacement per failed job, so a re-run of the same repair folds into it
  return _dispatch(repo, asset_note, trigger, f"retry:{failed_job}", retry_of = failed_job, landing = landing)


def dispatch_job_done(repo: Path, asset_note: Path, dedup_hint: str, *, landing: dict | None = None) -> dict:
  """
  Dispatch a `job-done` coordinator wake directly, without a git item.

  The postman calls this for a document whose coordinator job is not live once a writer's job
  goes DONE: no payload commit is made any more, so no git-watch item can carry the wake — the
  postman raises the sidecar flag and queues the coordinator itself. A wake without `landing` has the coordinator
  land the payload with `collect-job` inside its own wake and commit once; a wake with `landing` hands over a
  landing the postman already made and committed.

  Guarantees:
    - At most one coordinator job runs per document across every dispatch path: a live
      tracked job blocks a new dispatch, and a terminal or vanished one is cleared before
      this call queues its own job.
    - The decision NEVER reads a failed lookup as "no job is running": when the marker store exists but cannot be
      read, or reads but is no store (not UTF-8 text, not valid JSON, not a JSON object), the wake is refused before
      anything is queued; the `OSError` propagates, the core dispatch is not called and nothing is written.
    - The pending wake is consumed only once the coordinator job is queued: when the queue call raises, the wake
      is still raised, so a later tick dispatches it.
    - A `landing` given to the call travels verbatim in the queued job's payload under `landing`, and the job is
      handed the landing playbook; without `landing` the payload has no `landing` key and the playbooks are exactly
      those of the trigger. The coordinator reads the presence of that key to know the finished jobs are already
      landed and committed.

  Args:
    repo: Repository root.
    asset_note: The reviewed document's path.
    dedup_hint: Stable token for the core queue's dedup key (e.g. the DONE job ids).
    landing: The landing the postman already made and committed, carried in the job's payload under `landing` with
      the landing playbook attached; `None` for a wake the coordinator lands itself, whose payload then has no
      `landing` key.

  Returns:
    `{"action": "noop"}` when a live coordinator job already owns the document, or
    `{"action": "dispatched", "trigger", "job_id"}` on a fresh dispatch.

  Raises:
    RuntimeError: When the `lazycortex-core` CLI cannot be resolved or its dispatch call
      exits non-zero — the caller's sweep boundary decides what a failed dispatch means.
    OSError: When the marker store exists but cannot be read or reads but is no store (nothing is queued), the
      `lazycortex-core` CLI cannot be launched, or the marker cannot be written once the job is queued.
    ValueError: When the queue call's answer is not JSON.
  """

  # Contract:
  # At most one coordinator job runs per document across every dispatch path: a
  # `coordinator_job` marker naming a bundle that is still running blocks a new dispatch,
  # while one naming a finished, dead, cancelled, or vanished bundle is cleared before this
  # call queues its own job. The decision NEVER reads a failed lookup as "no job is running": when the marker store
  # exists but cannot be read, or reads but is no store (not UTF-8 text, not valid JSON, not a JSON object), the wake
  # is refused before anything is queued; the `OSError` propagates, the core dispatch is not called and nothing is
  # written.

  # Contract:
  # A `landing` given to the call travels verbatim in the queued job's request payload under the key `landing`,
  # and the job is handed the landing playbook; a call without `landing` queues a job whose payload has no
  # `landing` key and whose playbooks are exactly those of its trigger. The coordinator reads the presence of that
  # key to know the finished jobs are already landed and committed.

  # same one-live-job mutex as the git path: a running bundle keeps the turn, a terminal
  # one is cleared and this same call goes on to dispatch; a sidecar that cannot be read refuses the wake
  # here, before anything is queued
  tracked_job = _coordinator_job_id(_job_markers.read_checked(repo, asset_note))
  if tracked_job:
    # a still-running bundle keeps its turn — the pending wake stays raised for a later tick
    if is_job_live(repo, tracked_job):
      return { "action": "noop" }
    _job_markers.update(repo, asset_note, { JobMarker.COORDINATOR_JOB: None })

  # dedup on the DONE job set so a retry of the same landing folds into one queued job
  dedup_key = f"{_to_repo_rel(asset_note, repo)}:{_Trigger.JOB_DONE}:{dedup_hint}"

  # Contract:
  # The pending wake is consumed only once the coordinator job is queued: when the queue call raises, the
  # wake MUST still be raised, so a later tick dispatches it.

  # queue the coordinator job; only a queued job consumes the wake
  return _dispatch(repo, asset_note, _Trigger.JOB_DONE, dedup_key, landing = landing)


def _dispatch_path(
    repo: Path, raw_path: str, item: dict, settle: Callable[[Path, Path, str, dict], dict] | None = None,
) -> dict:
  """
  Run the coordinator tick for one changed document named by a repo-relative path.

  An edit of a part runs the tick of the document the part belongs to.

  Args:
    repo: Repository root the daemon spawned this worker in.
    raw_path: The document's repo-relative path, as the git-watch item carries it.
    item: The file-level git-watch item for that document (`path`, `sha`, `author_*`).
    settle: Asked first on an `operator-edit` or `review-entry` wake, or `None`.

  Returns:
    `{"action": "noop"}` when the document is gone from disk or nothing wakes the coordinator;
    `{"action": "mechanical", "trigger", "case", "sha"}` when the settle made the move itself; or
    `{"action": "dispatched", "trigger", "job_id"}` on a fresh dispatch.

  Raises:
    RuntimeError: When a settings layer is not valid JSON, or when the `lazycortex-core` CLI
      cannot be resolved or its dispatch call exits non-zero.
    OSError: When the marker store exists but cannot be read or reads but is no store, the `lazycortex-core` CLI
      cannot be launched, a marker write fails, or a part of the document cannot be read.
    ValueError: When the queue call's answer cannot be read.
    GitOpsError: When the history of the document's parts cannot be read.
  """
  asset_note = (repo / raw_path).resolve()

  # guard: the note was deleted or moved between the git-watch scan and this dispatch
  if not asset_note.is_file():
    return { "action": "noop" }

  # an edit of a part belongs to the review of the document the part is of
  note = _parts.find_note(asset_note)
  if note is not None:
    return dispatch_coordinator(repo, note, item, settle = settle, part = asset_note)
  return dispatch_coordinator(repo, asset_note, item, settle = settle)


def _rekey_path_item(repo: Path, item: dict, raw_path: str) -> dict:
  """
  Derive the file-level item for one member path of a grouped git-watch unit.

  Notes:
    - Spawns one `git log` subprocess in `repo` per call.

  Args:
    repo: Repository root to walk the document's history in.
    item: The grouped unit (`dir`, `paths`, `sha`, `author_name`, `author_email`).
    raw_path: The member path to build the file-level item for; taken literally, never as a pattern.

  Returns:
    A copy of `item` without `paths` / `dir`, carrying `path = raw_path` and the document's own
    last commit — at or before the unit's `sha` — as `sha` / `author_name` / `author_email`; the
    unit's range-level commit is kept when the document has no history at all, or when the
    unit's `sha` is unknown to git (a rewritten tip).
  """

  # Domain(review.coordinator):
  # # Each document of a batch is judged by its own last commit
  # A batch of changed documents arrives attributed to one commit, the last of the scanned range,
  # and that commit may not have touched a given document at all. Every judgement the coordinator
  # makes about a document — whether the change was an operator's, what the text looked like
  # before it, whether an operator edit lies buried under later system commits — reads the commit
  # that last changed that document, so each member of the batch is re-attributed to its own last
  # commit before it is judged. The lookup never reaches past the batch's own commit, so a batch
  # retried later still judges the state it was raised for and not a newer one.

  # the file-level shape: the unit's fields minus the batch keys, plus this member's path
  per_path = { key: value for key, value in item.items() if key not in (_ITEM_PATHS, _ITEM_DIR) }
  per_path[_ITEM_PATH] = raw_path

  # the document's own last commit, bounded at the unit's range tip when the unit carries one; the member
  # path is taken literally, so a name carrying glob characters never borrows a sibling's commit
  tip = item.get(_ITEM_SHA)
  head = subprocess.run(
      [ "git", "log", "-1", "--format=%H%x00%an%x00%ae", *([ tip ] if isinstance(tip, str) and tip else []),
        "--", f"{_LITERAL_PATHSPEC}{raw_path}" ],
      cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
  )

  # guard: no commit to key off — the range-level fields stay rather than losing the tick
  if head.returncode != 0 or not head.stdout.strip():
    return per_path
  own_sha, name, email = head.stdout.strip().split("\x00", 2)
  return { **per_path, _ITEM_SHA: own_sha, _ITEM_AUTHOR_NAME: name, _ITEM_AUTHOR_EMAIL: email }


def _dispatch_grouped(
    repo: Path, item: dict, paths: list, settle: Callable[[Path, Path, str, dict], dict] | None = None,
    *, deadline: float | None = None,
) -> int:
  """
  Fan a grouped git-watch unit out per path, reporting the paths this run did not handle.

  Notes:
    - Prints one JSON result line per handled path to stdout, in member order.
    - Writes one diagnostic line per failed path to stderr; a member that is not a non-empty
      string is skipped with a stderr line and is neither dispatched nor reported for retry.

  Args:
    repo: Repository root the daemon spawned this worker in.
    item: The grouped unit (`dir`, `paths`, `sha`, `author_name`, `author_email`).
    paths: The unit's member paths, iterated in order.
    settle: Asked first on an `operator-edit` or `review-entry` wake, or `None`.
    deadline: The monotonic time from which no document but the first is started, or `None` for no limit.

  Returns:
    Exit code: 0 when every path was handled; 1 when at least one raised or was not started in time, after
    printing `{"failed_paths": [...]}` naming those paths as the last stdout line.

  Raises:
    WorkerTerminated: When the runtime asked the worker to stop, after the paths not handled were printed.
  """
  # a member that is not a usable path is nothing to dispatch on and nothing to retry
  owed: list[str] = []
  for raw_path in paths:
    if isinstance(raw_path, str) and raw_path:
      owed.append(raw_path)
    else:
      sys.stderr.write(f"grouped git-watch item carries an unusable path: {raw_path!r}\n")

  # Domain(review.coordinator):
  # # A batch that does not fit its time continues on the next pass
  # A batch of changed documents is worked through one document at a time. Once half of the time the runtime allows
  # has passed, no further document is started, so the one under way has the other half to finish in. The first
  # document is always attempted, so every pass makes progress. What is left goes to the next pass in a fixed
  # order: the documents not started yet, then the ones that failed, then the one a stop interrupted. A document
  # that never fits its time therefore does not keep the others from their turn.

  # `owed` loses a document once it is handled, so at any moment it names what this run has not finished
  failed: list[str] = []
  total = len(owed)
  try:
    while owed:
      # guard: too little time is left to start another document; the first one is always attempted
      if len(owed) < total and deadline is not None and time.monotonic() >= deadline:
        break
      try:
        result = _dispatch_path(repo, owed[0], _rekey_path_item(repo, item, owed[0]), settle)
      # waiver: this unit's per-path error boundary — one broken document must not hide the others' results
      except Exception as error:
        # the document moves between the lists whole, whatever arrives meanwhile
        with TerminationHold.hold():
          sys.stderr.write(f"coordinator-dispatch: {owed[0]}: {error}\n")
          failed.append(owed.pop(0))
        continue

      # the result line and the bookkeeping land together, whatever arrives meanwhile
      with TerminationHold.hold():
        print(json.dumps(result))
        owed.pop(0)
  except WorkerTerminated:
    # the interrupted document goes last, so one that never fits its time does not keep the others from their turn
    if unhandled := [ *owed[1:], *failed, *owed[:1] ]:
      print(json.dumps({ _FAILED_PATHS: unhandled }))
    raise

  # every path handled — a clean exit retries nothing
  if not owed and not failed:
    return 0

  # the LAST stdout line narrows the daemon's retry to the paths not handled, the ones not started first
  print(json.dumps({ _FAILED_PATHS: [ *owed, *failed ] }))
  return 1


def _read_budget_sec() -> float | None:
  """
  Read how long the worker may go on starting documents of a unit.

  Returns:
    The seconds from the worker's start, or `None` when the runtime names no usable timeout.
  """
  # guard: a timeout that is absent or no number sets no limit
  try:
    timeout = float(os.environ.get(EnvVar.ROUTINE_TIMEOUT, ""))
  except ValueError:
    return None
  return timeout * _BUDGET_SHARE if timeout > 0 else None


def main(argv: list[str], *, settle: Callable[[Path, Path, str, dict], dict] | None = None) -> int:
  """
  Run one coordinator-dispatch tick from the command line, printing the result as JSON.

  Invoked by the `lazy-review.coordinator-watch` git-watch routine as `coordinator-dispatch
  <item-json> [--repo <dir>]`, spawned with `cwd = repo`; the tick works in the root of the checkout it is
  spawned in. The item is either the grouped unit the routine's default `group: "all"` produces
  (`dir`, `paths`, `sha`, `author_*`) — one worker call per tick carrying every changed document,
  printed as one JSON line per path — or a single file-level item (`path`, `status`, `sha`,
  `author_*`), printed as one line. The routine's own `filter.frontmatter` clause restricts
  matches to documents with `review_active: true`; a watch registered without the clause still
  works and costs one cheap read per document instead of a coordinator turn.

  Guarantees:
    - For a grouped unit that leaves at least one member path unhandled, the last stdout line is a JSON object
      whose `failed_paths` names exactly the unhandled member paths, the ones not started first; the exit code is 1.
    - A worker asked to stop with SIGTERM ends with exit code 143; for a grouped unit it first names the unhandled
      paths the same way, the interrupted one last.

  Notes:
    - Writes a diagnostic line to stderr for malformed input and for every path whose dispatch
      raised.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the current directory), and the checkout that directory sits in is the one
      worked in.
    settle: Asked first on an `operator-edit` or `review-entry` wake of every document, or `None`.

  Returns:
    Exit code: 0 on success; 1 when a grouped unit had at least one path whose dispatch raised, including a wake
    refused for a marker store that cannot be read or is no store, or a path not started because half of the
    routine's timeout had passed (the last stdout line is then `{"failed_paths": [...]}`); 143 when the worker was
    asked to stop; 2 when the item JSON is malformed or carries neither a usable `path` nor a non-empty
    `paths` list. A single file-level item whose dispatch raises is not caught: the exception escapes and the
    process exits non-zero.
  """

  # Contract:
  # For a grouped unit that leaves at least one member path unhandled, because its dispatch raised, the time ran out
  # or the worker was asked to stop, the LAST stdout line MUST be a JSON object whose `failed_paths` names exactly
  # the unhandled member paths, the ones not started first and an interrupted one last. The exit code MUST be 1, or
  # 143 for a worker asked to stop; the daemon narrows its retry to those paths and keeps their order.

  # the runtime asks a worker that outlived its timeout to stop before it kills it; the handler turns that request
  # into an exception an unfinished move settles on, or holds it back until a commit lands
  TerminationHold.install()
  try:
    return _run_tick(argv, settle)
  except WorkerTerminated as stop:
    sys.stderr.write(f"coordinator-dispatch: {stop}; what the tick left unfinished is owed to the next\n")
    return _TERMINATED_EXIT


def _run_tick(argv: list[str], settle: Callable[[Path, Path, str, dict], dict] | None) -> int:
  """
  Read the command line and run the tick it names.

  Args:
    argv: Command-line arguments, excluding the program name.
    settle: Asked first on an `operator-edit` or `review-entry` wake of every document, or `None`.

  Returns:
    The tick's exit code: 0 on success, 1 when a grouped unit left paths unhandled, 2 on a malformed item.

  Raises:
    WorkerTerminated: When the runtime asked the worker to stop.
  """
  # the time left for a unit counts from the worker's start
  budget = _read_budget_sec()
  deadline = time.monotonic() + budget if budget is not None else None

  # the CLI surface: the item and the repository it belongs to
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review coordinator-dispatch")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("item_json")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # guard: a git-watch item that is not valid JSON names nothing to dispatch
  try:
    item = json.loads(args.item_json)
  except json.JSONDecodeError:
    sys.stderr.write(MALFORMED_ITEM_TEMPLATE.format(item = args.item_json))
    return 2

  # a relative item path resolves against the checkout root of --repo, else of $LAZY_REPO_ROOT, else of the cwd
  repo = _review_locator.query_repo_root(args.repo)

  # a member list marks the grouped unit; a lone `path` marks the file-level item
  paths = item.get(_ITEM_PATHS) if isinstance(item, dict) else None

  # the grouped unit (`group: "all"` / `"dir"` / globs) fans out per member path in one tick
  if isinstance(paths, list) and paths:
    return _dispatch_grouped(repo, item, paths, settle, deadline = deadline)

  # the single file-level item names its one document under `path`
  raw_path = item.get(_ITEM_PATH) if isinstance(item, dict) else None

  # guard: not the shape a `changed_files` item takes — nothing to dispatch on
  if not isinstance(raw_path, str) or not raw_path:
    sys.stderr.write(f"git-watch item carries no {_ITEM_PATH!r}: {item!r}\n")
    return 2

  # run the tick and report its result as one JSON line on stdout
  print(json.dumps(_dispatch_path(repo, raw_path, item, settle)))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
