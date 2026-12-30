"""
Coordinator wake-trigger worker for the `lazy-spec.asset-coordinator-watch` and `lazy-spec.asset-coordinator-deletes`
git-watch routines.

Invoked once per tick, via a `type: git`, `watch: changed_files` routine (`lazycortex-core`'s
own file-level git-watch — see `routine_types._compute_git_items`) rather than a periodic
directory scan. Under the routine's default `group: "all"` the daemon hands every changed
markdown file of the tick to this worker as ONE `{dir: ".", paths, sha, author_name,
author_email}` item in a single JSON argv; a consumer that declared `group: "dir"` or a glob
list hands a `{dir, paths, ...}` item per matched directory instead, and `group: "file"` the
plain `{path, status, sha, author_name, author_email}` item per file. A non-bot commit
reaching this checkout IS trigger 1 (`operator-edit`) —
there is no dirty-tree signal to read, because the operator's edit lives in a different
checkout until it is committed AND pushed AND pulled here
(`.superpowers/sdd/2026-08-10-spec-coordinator/model-audit.md` § Step 0). Beyond that,
detects a non-empty `# Coordinator commands` section or a ticked option under one of the
coordinator's own `[!question]` callouts — and, when any of the three fires, dispatches one
`spec.asset-coordinator` expert job via the `lazycortex-core dispatch-job` CLI (the same § 1c
boundary contract `gate_dispatch.py` uses for launch-checkbox jobs). The `coordinator_job`
marker in `spec_job_markers.py`'s gitignored runtime sidecar enforces one active coordinator job per
asset; the git-watch routine's own cursor (not a marker) is what keeps a repeat tick with
no new commit from re-dispatching, and this worker's own dispatch-cursor store beside the
sidecar records the last item sha dispatched on per note, bounding the bot-buried-operator
lookback so an already-handled operator commit never re-dispatches. Because all of that lives
outside the note, neither stamping nor clearing it costs a commit, and no hand-edit of the
note can break the mutex; a wake itself writes and commits the note only when a frontmatter
stamp actually changed it.

The routine's `filter.any_of` also matches every authored doc carrying a non-null
`spec_doc_type` — an item naming one of those is resolved to its OWNING asset's status
folder-note, and dispatched on a `review_result` transition against a content-shaped marker
recorded on that note (`spec_coordinator_doc_state`), independent of the sibling commit's own
author (`CoordinatorTrigger.DOC_TRANSITION` — see `_resolve_doc_transition`).

The grouped `{dir, paths, sha, author_name, author_email}` item is the shape a tick normally
takes: every changed member of the range at once, under a `dir` that is the repo root (`.`)
by default. The `dir` is a coarse bucket, never an asset boundary — `main` splits the members
by the nearest status folder-note between each member's own folder and `dir`, so an asset
whose status note and/or sibling docs changed gets exactly one coordinator job per tick
regardless of how many of its members changed, honoring the same trigger priority as the
single-file form (COMMAND, halt, ANSWER, JOB_DONE, DOC_TRANSITION, OPERATOR_EDIT) but scanning
every member for a `review_result` transition in one pass instead of one file at a time, and
counting a commit as OPERATOR_EDIT only when it is a non-bot commit that touched the status note
or a member not under active review (a `review_active: true` member is excluded); the history
search for a recent operator commit walks those same paths. A member no status note owns is dispatched as the
single-file item it would have been ungrouped. When one owner's or one orphan's dispatch raises, the rest
of the tick still runs, and the worker closes with the daemon's partial-failure line —
`{"failed_paths": [...]}` last on stdout, exit 1 — so only those members are retried.

The `lazy-spec.asset-coordinator-deletes` routine (`watch: deleted_files`, no frontmatter filter) feeds the
same worker, so an item may name paths that no longer exist. A deleted path wakes the note that still
owns its place as an ordinary operator edit: the asset's status note while the asset folder stands,
else the owning product's level note. A system document deleted from the spec content root wakes the
catalog root's level note, and one deleted from a product root wakes that product's level note. A product's release
plan, `releases/plan.md`, changed or deleted, belongs to the product's level note as well. A
deletion authored by a bot identity, or one no coordinated note owns, wakes nothing. In a grouped
item, a deleted sibling of an asset still on disk joins that asset's one dispatch.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Callable, Collection, Iterable, Iterator, Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_settle  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_tick  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_warnings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import requires_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_rows  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_doc_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from termination_hold import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    TerminationHold,
    WorkerTerminated,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    LEVEL_ROLES,
    AnsweredQuestionKey,
    AssetTypeKey,
    AttachmentKey,
    CoordinatorPlaybook,
    CoordinatorTrigger,
    Gate,
    JobMarker,
    LevelDoc,
    PluginErrorCause, PluginIncident,
    ReleaseKey,
    ReviewResultValue,
    Section,
    SpecCascadeKey,
    SpecCoordinatorDocStateKey,
    SpecCoordinatorReadyStateKey,
    SpecHaltKey,
    SpecKey,
    SpecTargetsKey,
    SpecValue,
    Stage,
    StageKey,
    TickAction,
)


# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"
# The exit code of a tick the runtime asked to stop, the shell's code for a SIGTERM
_TERMINATED_EXIT = 143

# The fixed expert this worker ever dispatches — unlike `gate_dispatch`'s per-checkbox review-
# class resolution, the coordinator is one persona for every asset (`spec.asset-coordinator`,
# registered live per `lazy-spec.coordination-playbook.md` § 1), never resolved from a review class.
_COORDINATOR_EXPERT = "spec.asset-coordinator"

# The second persona this worker routes to, chosen by the woken folder-note's own `spec_role`
# rather than by anything on the wire: a level note (`LEVEL_ROLES` — a product's own note or the
# catalog root's) is this expert's, every asset status note stays `_COORDINATOR_EXPERT`'s.
_CATALOG_EXPERT = "spec.catalog-coordinator"

# The guideline role folded into context via `gate_dispatch.collect_guideline_paths`, per
# `lazy-spec.coordination-playbook.md` § 3 layer 3 (`products[<key>].guidelines.coordinator` + `"*"`).
_COORDINATOR_ROLE = "coordinator"
_GUIDELINES_KEY = "guidelines"

# Bot identity for this worker's own commit (frontmatter stamps) — the `@bot.`
# substring is what the coordinator's own self-suppression check (playbook § 1) relies on to
# never re-wake itself on this worker's writes.
_DISPATCH_AUTHOR_NAME = "lazy-spec.asset-coordinator-watch"
_DISPATCH_AUTHOR_EMAIL = "lazy-spec.asset-coordinator-watch@bot.invalid"

# This worker's own dispatch-cursor store beside the job-marker sidecar: one sha per note — the
# last git-watch item dispatched on — bounding `_has_operator_authored_recently`'s scan so an
# already-handled operator commit never re-dispatches. Runtime scratch like the sidecar: losing
# it costs at most one duplicate dispatch, so it is rebuilt rather than guarded.

# Decision: the lookback bound lives in a gitignored runtime store, not in a `# History` wake
# line whose commit doubled as the bound — the wake lines were daemon mechanics polluting an
# operator-facing section, and on a single-daemon deployment the sidecar loses nothing the
# commit protected; the cost accepted is one possible duplicate dispatch on a checkout whose
# store is fresh, which the dedup key and the active-job guard absorb.

_CURSOR_TMP_SUFFIX = ".tmp"

# Frontmatter key listing the requests a document was attributed to — a small literal kept local
# rather than imported, so the module takes on no import coupling for one string.
_SPEC_SOURCE_REQUESTS = "spec_source_requests"

# Bundle wire key naming the protocol references `lazycortex-core dispatch-job` unions with the
# dispatching routine's own — a small literal kept local rather than imported, so the module takes
# on no import coupling for one string.
_WIRE_PROTOCOLS = "protocols"

# The playbook slices a coordinator job carries beside the common playbook, keyed by its wake trigger; every trigger
# is listed, an empty tuple meaning the common playbook alone
_TRIGGER_SLICES: dict[str, tuple[str, ...]] = {
    CoordinatorTrigger.OPERATOR_EDIT: (),
    CoordinatorTrigger.COMMAND: (),
    CoordinatorTrigger.ANSWER: (),
    CoordinatorTrigger.JOB_DONE: ( CoordinatorPlaybook.JOB_RESULT_PLAYBOOK, ),
    CoordinatorTrigger.DOC_TRANSITION: ( CoordinatorPlaybook.COHERENCE_PLAYBOOK, ),
    CoordinatorTrigger.ASSET_APPROVED: (),
    CoordinatorTrigger.RELEASE_START: (),
    CoordinatorTrigger.RELEASE_CLOSED: (),
    CoordinatorTrigger.DOC_LANDED: (),
    CoordinatorTrigger.RELEASE_MEMBER: (),
    CoordinatorTrigger.TICK_PENDING: (),
    CoordinatorTrigger.STATE_RECHECK: (),
    CoordinatorTrigger.CASCADE_TARGET_APPROVED: (),
    CoordinatorTrigger.ASSET_MATERIALIZED: (),
}


def _select_role_gate_rules(is_level: bool, asset_type: str) -> tuple[str, ...]:
  """
  Name the gate rules a coordinator job carries beside the common gate rules, by the note it woke on.

  Args:
    is_level: Whether the job woke on a level note.
    asset_type: The `spec_asset_type` of the asset note the job woke on, empty on a level note.

  Returns:
    The level gate rules on a level note, the release gate rules on a release note, nothing on any other note.
  """

  # the level gate rules belong to the level coordinator alone
  # guard: a level note reads the level gate rules
  if is_level:
    return ( CoordinatorPlaybook.LEVEL_GATE_RULES, )

  # the release gate rules belong to a release's own note alone
  return ( CoordinatorPlaybook.RELEASE_GATE_RULES, ) if asset_type == ReleaseKey.ASSET_TYPE else ()

# The `recheck-state` verb's status-note suffix, error key and failure exit code.
_RECHECK_NOTE_SUFFIX = ".md"
_RECHECK_ERROR = "error"
_RECHECK_EXIT_FAILED = 2
# The dispatch answers the `recheck-state` verb exits 0 on: a queued recheck, or one the note has no use for.
_RECHECK_ACCEPTED = frozenset({ TickAction.DISPATCHED, TickAction.NOOP })
# The raised wakes a tick with no trigger of its own redeems against the asset's current state
_REDEEMED_WAKES = frozenset({
    JobMarker.JOB_DONE, JobMarker.DECLINED, JobMarker.TICK_PENDING, JobMarker.EDIT_MOVED,
})
# The raised wakes any dispatch of the asset consumes, whichever trigger won, since none waits for a trigger of its
# own
_ANY_DISPATCH_WAKES = frozenset({ JobMarker.DECLINED, JobMarker.TICK_PENDING, JobMarker.EDIT_MOVED })

# Settings-section keys for the vault-wide coordination-rules doc (`lazy-spec.config-protocol.md`).
_SPEC_SECTION = "spec"
_COORD_RULES_KEY = "coordination_rules"

# Product-record key holding a product's vault-relative spec-content path (`resolve_product.py`).
_SPEC_PATH_KEY = "spec_path"

# `[!question]` callout detection and its ticked-option marker, per
# `lazy-spec.coordination-playbook.md` § 11. `_QUESTION_HEAD_RE` alone matches ANY `[!question]`
# callout, coordinator-authored or not — `_QUESTION_ATTRIBUTIONS` is what narrows a ticked one
# down to the coordinator's own pen (below).
_QUESTION_HEAD_RE = re.compile(r"^>\s*\[!question\]")
_CALLOUT_HEAD_RE = re.compile(r"^>\s*\[!")
_TICKED_OPTION_RE = re.compile(r"^>\s*-\s*\[x\]\s*(.*)$", re.IGNORECASE)

# The closing lines both coordinator personas sign their own `[!question]` callouts with
# (`lazy-spec.asset-coordinator.md` "Your pen" + `lazy-spec.coordination-playbook.md` § 11) — each its LAST quoted
# line, exactly. An expert-authored or operator-authored `[!question]` never carries either, so a ticked option
# under one of THOSE blocks never satisfies `_find_ticked_question_block`'s attribution check below and never wakes
# the ANSWER trigger. A level note's questions are signed by the catalog persona, so membership in this one set is
# what lets one ladder serve both. The set is the one `note_ops` reads too, so the answer check and the tick
# clearing recognise the same questions.
_QUESTION_ATTRIBUTIONS = note_ops.QUESTION_SIGNATURES

# ATX heading boundary: a line opening with one to six `#` and whitespace ends the section above it.
_HEADING_RE = re.compile(r"^#{1,6}\s")

# HTML comment span — strips the shipped `<!-- ... -->` placeholder before the emptiness test,
# so a section that still carries only the scaffolded instruction comment reads as empty.
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# Self-suppression substring — any commit author whose email contains this never counts as
# operator activity (`lazy-spec.coordination-playbook.md` § 1).
_BOT_MARK = "@bot."

# Wire keys on a `changed_files` git-watch item (`routine_types._compute_git_items`).
_ITEM_PATH = "path"
_ITEM_AUTHOR_NAME = "author_name"
_ITEM_AUTHOR_EMAIL = "author_email"
_ITEM_SHA = "sha"

# Additional wire keys on a grouped git-watch item (`routine_types._group_git_items`) — `dir`
# replaces `_ITEM_PATH` as the item's own subject, `paths` names every changed member under it.
_ITEM_DIR = "dir"
_ITEM_PATHS = "paths"

# Key of the partial-failure line a `command` worker prints LAST on stdout before exiting
# non-zero (`lazy-core.routine-types-schema.md` § Partial failure of a multi-path unit): the
# daemon retries only the member paths it names, never the paths that already dispatched.
_FAILED_PATHS = "failed_paths"

# `spec_role` value naming an asset's own status folder-note — the one role that runs the asset
# ladder; a document lying directly in a product root or the content root resolves to a level
# note instead, and a loose document to a folder-note carrying neither role, which is skipped.
_SPEC_ROLE_STATUS = "status"

# The most recent commits of the judged paths, skip-marked ones left out, the author lookback judges for an
# operator commit buried under a bot one, whether it scans the span after the cursor or the history without one.
_AUTHOR_LOOKBACK_COMMITS = 10

# The most commits of the judged paths' history the author lookback reads when no cursor bounds it, skip-marked ones
# included; a longer run of skip-marked commits hides an older operator commit.
_AUTHOR_HISTORY_CEILING = 1000

# The `Lazy-Watch` git trailer key and its exempting value (compared case-insensitively): a commit
# carrying `Lazy-Watch: skip` is automated bookkeeping and never counts as an operator edit.
_WATCH_TRAILER_KEY = "Lazy-Watch"
_WATCH_TRAILER_SKIP = "skip"

# `git log --format` for the author lookback: a record separator, the author email, a NUL, then the
# values of the commit's `Lazy-Watch` trailer.
_AUTHOR_LOG_FORMAT = f"--format=%x1e%ae%x00%(trailers:key={_WATCH_TRAILER_KEY},valueonly)"

# The opening of git's trailer placeholder, which a git older than 2.22 prints as written instead of expanding it,
# and the format read instead: a record separator, the author email, a NUL, then the whole message.
_TRAILER_PLACEHOLDER = "%(trailers"
_AUTHOR_MESSAGE_FORMAT = "--format=%x1e%ae%x00%B"

# `git log --format` for the text-only window: a record separator, the commit sha, a NUL, the author email, a NUL,
# then the whole message.
_WINDOW_LOG_FORMAT = "--format=%x1e%H%x00%ae%x00%B"

# The revision the text-only window ends at.
_GIT_HEAD = "HEAD"

# The git change status of a modified file, the opening letters of a rename's or a copy's status, the extension of
# an asset document, and the asset's report files whose every edit wakes the coordinator: the release gates read
# them as a journal.
_GIT_STATUS_MODIFIED = "M"
_GIT_STATUS_PAIRED = ( "R", "C" )
_MARKDOWN_SUFFIX = ".md"
_WAKING_REPORT_NAMES = frozenset({ "code-report.md", "test-report.md" })
# A paragraph break of a commit message, one trailer line of its closing paragraph (a key, a colon, the value),
# and the openings of a trailer's continuation line.
_PARAGRAPH_BREAK_RE = re.compile(r"\n[ \t]*\n")
_TRAILER_LINE_RE = re.compile(r"^([A-Za-z0-9-]+)[ \t]*:[ \t]*(.*)$")
_CONTINUATION = ( " ", "\t" )

# The two frontmatter keys the busy-guard used to stamp before the sidecar-declined migration —
# their bare string values, kept local because the shared key vocabulary dropped both once every
# writer of them retired. Read-only here: an old
# install's note still carrying either is treated as a declined-wake for one tick and the keys
# are stripped (`_strip_legacy_pending`), never re-written.
_LEGACY_PENDING_EDIT_KEY = "spec_coordinator_pending_edit"
_LEGACY_PENDING_DOC_KEY = "spec_coordinator_pending_doc"


def read_section_body(body: str, heading: str) -> str:
  """
  Extract the text inside the section opened by `heading`, up to the next ATX heading.

  Args:
    body: The folder-note section text to search.
    heading: The exact heading line to locate (e.g. `# Coordinator commands`).

  Returns:
    The stripped section text — with `heading`'s own protected-owner tag line and any HTML
    comment removed first — or `""` when the heading is absent or its section is empty.
  """
  # locate the heading line itself
  lines = body.splitlines()
  head_idx = None
  for idx, line in enumerate(lines):
    if line.strip() == heading:
      head_idx = idx
      break

  # guard: heading not present — nothing to extract
  if head_idx is None:
    return ""

  # the next real ATX heading closes the section; absent one, the section runs to the end
  end = len(lines)
  for pos in range(head_idx + 1, len(lines)):
    if _HEADING_RE.match(lines[pos]):
      end = pos
      break

  # drop the section's own `#protected/<owner>/<region>` tag line — structural
  # scaffolding, never operator content; an operator line that happens to match some OTHER
  # section's tag still counts, so this only ever strips the tag this exact heading owns
  section_lines = lines[head_idx + 1:end]
  if section_lines and section_lines[0].strip() == note_ops.PROTECTED_MARKERS.get(heading):
    section_lines = section_lines[1:]

  # drop the section's own explainer line the same way — self-description, never operator content
  if section_lines and note_explainers.is_explainer_line(section_lines[0], heading):
    section_lines = section_lines[1:]

  # strip HTML comments before the emptiness test — the shipped template placeholder is one,
  # and it must never read as operator-authored content
  return _HTML_COMMENT_RE.sub("", "\n".join(section_lines)).strip()


def _is_attributed_ticked_block(ticked: bool, block_lines: list[str]) -> bool:
  """
  Check whether a candidate `[!question]` block is both ticked and the coordinator's own.

  A ticked block whose last non-empty quoted line is not one of the coordinator personas'
  attribution lines (compared trimmed) is a foreign — expert-authored or otherwise
  non-coordinator — question that happens to carry a ticked option; it is never an answer to
  one of the coordinator's own questions. Trailing empty quoted lines (a bare `>` continuation
  after the attribution) are ignored.

  Args:
    ticked: Whether the block carries a ticked `- [x]` option.
    block_lines: The block's accumulated raw lines, head line first.

  Returns:
    True when `ticked` is set and the last non-empty line in `block_lines` trims to one of
    `_QUESTION_ATTRIBUTIONS`.
  """

  # Domain(spec.lifecycle):
  # # Attributed-answer detection
  # A ticked option under a question callout counts as an answer to the coordinator only when
  # the callout carries the coordinator's own signed closing line — a question an expert or an
  # operator raised, even ticked, is never mistaken for a reply to something the coordinator
  # itself asked. Two personas share this recognition, each signed with its own line, so a note
  # that hosts both an asset-level and a product-level coordinator still tells their own
  # questions apart. Scanning back past any blank continuation line before comparing the
  # signature also matters, since a trailing blank line under a genuine signature must not
  # defeat a real match.

  # an unticked block never reaches ANSWER regardless of attribution
  if not ticked:
    return False

  # scan backward past any trailing blank quoted line (bare `>`) to the last substantive one
  for line in reversed(block_lines):
    stripped = line.strip()

    # a blank quote continuation carries no content to compare — keep scanning back
    if stripped == ">":
      continue
    return stripped in _QUESTION_ATTRIBUTIONS
  return False


def _is_answered(ticked: list[str]) -> bool:
  """
  Judge whether a question's ticked options make an answer.

  Args:
    ticked: The texts of the question's ticked options.

  Returns:
    True when at least one option is ticked and the ticks do not contradict each other.
  """
  return bool(ticked) and not note_ops.ticks_contradict(ticked)


def _find_ticked_question_block(body: str) -> str | None:
  """
  Locate the first coordinator-attributed `[!question]` callout in `body` answered by its ticked `- [x]` options.

  A block whose ticked options contradict each other is no answer and is skipped like an unticked one.

  A ticked block that does NOT end in one of the coordinator personas' own attribution lines is
  skipped rather than returned — scanning continues past it, so a foreign ticked question
  earlier in the body never hides a genuine coordinator question further down.

  Args:
    body: The folder-note section text to search.

  Returns:
    The matching block's raw text (from its `[!question]` head line through its attribution
    line), or None when no `[!question]` block carries both a ticked option and the
    coordinator's own attribution.
  """
  in_block = False
  ticked: list[str] = []
  block_lines: list[str] = []

  # walk the body once, tracking whether the current line sits inside a `[!question]` block
  for line in body.splitlines():
    stripped = line.strip()

    # entering a [!question] callout — flush a prior attributed-ticked block first
    if _QUESTION_HEAD_RE.match(stripped):
      if in_block and _is_attributed_ticked_block(_is_answered(ticked), block_lines):
        return "\n".join(block_lines)
      in_block, ticked, block_lines = True, [], [line]
      continue

    # lines outside a question block are passed over
    if not in_block:
      continue

    # a different callout starts, or the quote-block ends — this question block is over
    if _CALLOUT_HEAD_RE.match(stripped) or not stripped.startswith(">"):
      if _is_attributed_ticked_block(_is_answered(ticked), block_lines):
        return "\n".join(block_lines)
      in_block = False
      continue
    block_lines.append(line)
    if option := _TICKED_OPTION_RE.match(stripped):
      ticked.append(option.group(1))

  # the body ended while still inside an attributed-ticked block (no trailing heading)
  if in_block and _is_attributed_ticked_block(_is_answered(ticked), block_lines):
    return "\n".join(block_lines)
  return None


def compute_answer_fingerprint(block: str) -> str:
  """
  Compute a content fingerprint for a ticked `[!question]` block.

  Args:
    block: The ticked question block's raw text, as returned by `_find_ticked_question_block`.

  Returns:
    A hex digest identifying this exact block content.
  """

  # Decision: content hash, not a commit sha — `model-audit.md` I-A: a sha-valued marker can name a
  # commit the daemon later rewrites or destroys on a push conflict, permanently losing the
  # marker's meaning; a content hash keeps meaning whatever commit currently carries this text

  # the digest of the block's exact text is the fingerprint
  return hashlib.sha256(block.encode()).hexdigest()


def _parse_unskipped_authors(log_output: str) -> list[str]:
  """
  Return the author emails of the logged commits that are not marked `Lazy-Watch: skip`.

  Args:
    log_output: Output of `git log` whose format prints each commit's author email and `Lazy-Watch` trailer
      values.

  Returns:
    The author emails, in log order, of every commit whose `Lazy-Watch` trailer is absent or has no
    value equal to `skip` (compared case-insensitively); empty when no commit qualifies.
  """
  emails: list[str] = []

  # one record per commit: the email, a NUL, then the commit's `Lazy-Watch` trailer values
  for record in log_output.split("\x1e"):
    email, _, trailer_values = record.partition("\x00")

    # guard: the leading split piece before the first separator is empty
    if not email.strip():
      continue

    # a commit marked `Lazy-Watch: skip` is automated bookkeeping, so it is left out
    if any(value.strip().lower() == _WATCH_TRAILER_SKIP for value in trailer_values.splitlines()):
      continue
    emails.append(email.strip())
  return emails


def _query_unskipped_authors(repo_root: Path,
                             span: str,
                             paths: list[str],
                             *,
                             max_count: int | None = None) -> list[str] | None:
  """
  Return the author emails of the paths' commits in a span that are not marked `Lazy-Watch: skip`.

  Notes:
    - Spawns one `git log` subprocess over the span.
    - When the git in use prints the trailer placeholder unexpanded (older than 2.22), the commits' whole messages
      are read with one more `git log` and their trailer blocks are parsed instead.

  Args:
    repo_root: The repository root to run `git` in.
    span: The revision or `<from>..<to>` range to scan.
    paths: The repo-relative paths whose commits are scanned; a commit touching any of them counts once.
    max_count: The most commits of the span to read, skip-marked ones included; `None` reads the whole span.

  Returns:
    The author emails in log order of every commit whose `Lazy-Watch` trailer is absent or has no value equal to
    `skip` (compared case-insensitively); `None` when git cannot read the span.
  """
  # the paths' commits in the span, at most the asked count of them, with the trailer values git resolves itself
  bound = [ f"--max-count={max_count}" ] if max_count is not None else []
  logged = subprocess.run(
      [ "git", "log", *bound, _AUTHOR_LOG_FORMAT, span, "--", *paths ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: a span git cannot read names no author
  if logged.returncode != 0:
    return None

  # a git that knows the trailer placeholder has resolved it already, and its answer is read as it stands
  if _TRAILER_PLACEHOLDER not in logged.stdout:
    return _parse_unskipped_authors(logged.stdout)

  # an older git printed the placeholder as written, so each whole message is read and its trailer block parsed
  messages = subprocess.run(
      [ "git", "log", *bound, _AUTHOR_MESSAGE_FORMAT, span, "--", *paths ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )
  return [
    email.strip() for email, _, message in ( record.partition("\x00") for record in messages.stdout.split("\x1e") )
    if email.strip() and not any(
      value.lower() == _WATCH_TRAILER_SKIP for value in _parse_trailer_values(message, _WATCH_TRAILER_KEY)
    )
  ] if messages.returncode == 0 else None


def _parse_trailer_values(message: str, key: str) -> list[str]:
  """
  Return the values a commit message's trailer block gives to one trailer key.

  Args:
    message: The whole commit message.
    key: The trailer key to read, compared without letter case.

  Returns:
    The stripped values in the order written; empty when the message has no trailer block, when its closing
    paragraph is prose, or when the key does not occur.
  """
  # guard: the closing paragraph is the trailer block, never the subject paragraph alone, so a message of one
  # paragraph carries no trailer block
  if len(paragraphs := [ part for part in _PARAGRAPH_BREAK_RE.split(message.strip()) if part.strip() ]) < 2:
    return []

  # each line of the closing paragraph, read as a trailer where it is one
  lines = paragraphs[-1].splitlines()
  matches = [ _TRAILER_LINE_RE.match(line) for line in lines ]

  # guard: a closing paragraph with a line that is neither a trailer nor its continuation is prose
  if not all(
    match is not None or line.startswith(_CONTINUATION) for match, line in zip(matches, lines, strict = True)
  ):
    return []

  # every value of the key, compared without letter case as git compares trailer keys
  return [
    match.group(2).strip() for match in matches if match is not None and match.group(1).lower() == key.lower()
  ]


def _query_commit_touched(repo_root: Path, sha: str, paths: list[str]) -> bool:
  """
  Query git for whether one commit changed any of the given paths.

  Notes:
    - Spawns one `git diff-tree` subprocess.

  Args:
    repo_root: The repository root to run `git` in.
    sha: The commit to inspect.
    paths: The repo-relative paths to look for among the commit's changes.

  Returns:
    True when a non-merge commit's own change against its first parent names at least one of the paths; False
    when it names none, when git cannot read the commit, or when the commit is a merge commit, which is read as
    touching nothing.
  """
  # the commit's own changed names, narrowed to the paths
  changed = subprocess.run(
      [ "git", "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, "--", *paths ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )
  return changed.returncode == 0 and bool(changed.stdout.strip())


def _find_all_signal_paths(repo_root: Path, item: dict, asset_note: Path, members: list[Path]) -> list[str]:
  """
  Return the repo-relative paths of a grouped tick whose operator commits count as an operator-edit signal.

  Args:
    repo_root: The repository root the paths are named against.
    item: The grouped git-watch item (`paths` names every changed member, the note included when it changed).
    asset_note: The asset's own status folder-note path.
    members: The tick's sibling-doc member paths, excluding the status note itself.

  Returns:
    The status note when the item names it, then every member that is not under active review, in member order;
    empty when neither applies.
  """
  # the note itself is a signal whenever the tick changed it; a member only while no review owns it
  signals = ([ asset_note ] if _has_group_note_changed(item, asset_note, repo_root) else []) + [
    member for member in members if _is_member_signal_eligible(member)
  ]
  root = repo_root.resolve()
  return [ path.resolve().relative_to(root).as_posix() for path in signals ]


def _query_item_operator_signal(repo_root: Path, item: dict, paths: list[str]) -> bool:
  """
  Query git for whether the item's own commit is an operator commit that touched one of the signal paths.

  Notes:
    - Spawns one `git diff-tree` subprocess when the item's author is not a bot.

  Args:
    repo_root: The repository root to run `git` in.
    item: The git-watch item whose `sha` and `author_email` are judged.
    paths: The repo-relative signal paths.

  Returns:
    True when the item's author is not `@bot.`-marked and its commit changed at least one of `paths`; False when the
    author is a bot, the item carries no `sha`, `paths` is empty, or the commit changed none of them.
  """
  # a bot's commit is never an operator edit
  if _BOT_MARK in item.get(_ITEM_AUTHOR_EMAIL, ""):
    return False

  # guard: a missing commit or no signal path leaves nothing to judge
  if not item.get(_ITEM_SHA) or not paths:
    return False

  # only the commit's own changes decide, never another commit of the same window
  return _query_commit_touched(repo_root, str(item[_ITEM_SHA]), paths)


def _has_operator_authored_recently(repo_root: Path,
                                    item: dict,
                                    cursor: str | None,
                                    *,
                                    paths: list[str] | None = None) -> bool:
  """
  Check whether the item's commit, or a recent commit on the judged paths, has a non-`@bot.` author.

  Args:
    repo_root: The repository root to run `git` in.
    item: The git-watch `changed_files` item for this note.
    cursor: The last item sha this worker dispatched on for the note, from the dispatch-cursor
      store; None when nothing is recorded yet.
    paths: The repo-relative paths whose commits are judged; None judges the item's own `path`.

  Returns:
    True when the item's own author is non-bot (with `paths` given, only when its commit changed one of
    them), or when a non-bot author appears among the most recent commits of the judged paths, a fixed
    number of them. Commits marked `Lazy-Watch: skip` are left out before that number is taken. Those
    commits are the ones after `cursor` when it is usable, otherwise the paths' latest history up to the
    item's commit. A non-bot commit older than that window does not count. When no cursor is usable, the
    scan reads at most a fixed ceiling of the paths' commits, skip-marked ones included, and ends with
    False as soon as it reaches the worker's own historic wake commit. False otherwise, including when
    the item carries no usable `sha` or no path to judge.
  """

  # Domain(spec.lifecycle):
  # # Buried-operator-commit rescue for a git-watch tick
  # A change watch hands the coordinator only the single most recent commit on a document's own
  # path, so an operator's edit is invisible to that commit alone whenever an automated commit
  # lands on the same path afterward, inside the same watch window — the operator's edit is
  # buried under the newer one. The rescue reads the document's own commit history (for a
  # grouped tick of an asset, the history of a set of documents, see below) since the
  # last commit the coordinator actually reacted to, up to the watch item's commit, and judges
  # only the most recent of those commits, a fixed number of them (ten). A commit in that
  # selection authored by someone other than the automation's own identity is proof an operator
  # touched the document during the window, even though the watch item itself points at the
  # later, automated commit. An operator commit buried under more than that fixed number of
  # newer automated commits is therefore missed. Without a known starting point for the scan,
  # the rescue instead reads the document's most recent commits, up to a fixed ceiling on how
  # many it reads, and judges the same fixed number of most recent ones among them; it stops
  # early the moment it reaches one of the coordinator's own historic commits, since everything
  # before that point has already been accounted for.
  # A commit in the scanned span that carries the git trailer `Lazy-Watch` with the value
  # `skip` (compared case-insensitively) is left out of the scan: whatever its author, it is never
  # counted as an operator commit, and it is never the commit that bounds the scan. Such commits
  # are dropped before the fixed number of most recent commits is taken, so they never use up
  # that number. With a last reacted-to commit, a long run of them therefore hides nothing the
  # fixed number would have shown. Without one, they still count toward the ceiling of commits
  # read, so a long enough run of them can push an operator commit past that ceiling. A commit
  # without the trailer, or with any other value of it, is judged as before.
  # A grouped tick of an asset widens the rescue from one document to a set of documents: the
  # asset's status note when this tick changed it, plus every changed document of the asset that
  # is not under active review. A document under active review belongs to the review loop, so a
  # commit that touched only such a document is never counted as an operator edit, whatever else
  # changed in the same window. The same set decides the tick's own commit: it counts as an
  # operator edit at once only when its author is not the automation's identity and that commit
  # itself changed one of those documents; a commit by someone else that touched none of them
  # proves nothing and falls through to the history scan like any automated one.

  # an item whose own author is non-bot answers the check at once: without `paths` for the item's own `path`, with
  # `paths` (the status note and the changed members not under active review) only when its commit changed one
  if paths is None and _BOT_MARK not in item.get(_ITEM_AUTHOR_EMAIL, ""):
    return True
  if paths is not None and _query_item_operator_signal(repo_root, item, paths):
    return True

  # a bot-authored tip can bury an operator commit on the judged paths within one pull batch — `paths` when given,
  # else the item's own `path` — so their history ending at the item's commit is read for one
  sha = item.get(_ITEM_SHA)
  judged = paths if paths is not None else [ str(item[_ITEM_PATH]) ] if item.get(_ITEM_PATH) else []

  # guard: nothing to scan without a commit and a path
  if not sha or not judged:
    return False

  # the cursor bounds the scan to commits this worker has not dispatched on yet, so one operator commit never
  # re-fires on every later bot tick; a cursor git no longer knows (rewritten history, a sha recorded on another
  # checkout) falls through to the fixed window below
  # git is asked for the judged paths' whole history in the span, so the window counts only the commits left
  # after the skip-marked ones are dropped
  # limit: either scan is blind past `_AUTHOR_LOOKBACK_COMMITS` unskipped bot commits; judge all of the span to
  # lift it
  if cursor and (ranged := _query_unskipped_authors(repo_root, f"{cursor}..{sha}", judged)) is not None:
    return any(_BOT_MARK not in email for email in ranged[:_AUTHOR_LOOKBACK_COMMITS])

  # no usable cursor: a fixed-size window of the judged paths' own recent authors, ending at the
  # item's reported tip, read from at most `_AUTHOR_HISTORY_CEILING` commits of its history.
  # limit: blind past `_AUTHOR_HISTORY_CEILING` commits of the judged paths, skip-marked ones included;
  # a cursor lifts it
  recent = _query_unskipped_authors(repo_root, sha, judged, max_count = _AUTHOR_HISTORY_CEILING)
  for email in (recent or [])[:_AUTHOR_LOOKBACK_COMMITS]:
    if _BOT_MARK not in email:
      return True

    # this worker's own historic wake commit proves everything older was already
    # dispatched on — the worker no longer writes such commits, but pre-cursor installs still
    # carry them, and they keep bounding the window until a cursor is stamped
    if email == _DISPATCH_AUTHOR_EMAIL:
      return False
  return False


def cursor_store_path(repo_root: Path) -> Path:
  """
  Return the path of this worker's dispatch-cursor store.

  Args:
    repo_root: Repository root holding the gitignored `.runtime/` directory.

  Returns:
    Absolute path of `<repo>/.runtime/lazy-specs.dispatch-cursors.json`, whether or not it
    exists.
  """
  return spec_job_markers.cursor_path(repo_root)


def _is_ancestor(repo_root: Path, ancestor: str, descendant: str) -> bool:
  """
  Check whether one commit is reachable from another.

  Args:
    repo_root: The repository root to run `git` in.
    ancestor: The commit that must be reachable.
    descendant: The commit reachability is checked from.

  Returns:
    True when `ancestor` is `descendant` itself or one of its ancestors; False otherwise,
    including when either hash is unknown to the repository.
  """
  return subprocess.run(
      [ "git", "merge-base", "--is-ancestor", ancestor, descendant ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  ).returncode == 0


def _read_dispatch_cursor(repo_root: Path, asset_note: Path) -> str | None:
  """
  Read the note's dispatch cursor — the last item sha this worker dispatched on.

  Args:
    repo_root: Repository root holding the cursor store.
    asset_note: The asset status folder-note the cursor belongs to.

  Returns:
    The recorded sha, or None when the store is absent, unreadable, or holds nothing usable for
    this note — a corrupt store is runtime scratch and re-derives itself, so it never fails a
    tick.
  """
  # only a non-empty string is a usable sha bound; an absent or mangled store records nothing
  value = _read_cursor_store(repo_root).get(spec_job_markers.note_key(repo_root, asset_note))
  return value if isinstance(value, str) and value else None


def _stamp_dispatch_cursor(repo_root: Path, asset_note: Path, sha: object) -> None:
  """
  Record the item sha this tick dispatched on, so later lookbacks scan only past it.

  Args:
    repo_root: Repository root holding the cursor store.
    asset_note: The asset status folder-note the cursor belongs to.
    sha: The handled item's commit sha; a falsy or non-string value (a synthetic
      wake carries no commit) records nothing.
  """
  # guard: a synthetic wake has no commit to bound a later lookback with
  if not isinstance(sha, str) or not sha:
    return

  # an absent or mangled store starts empty — it is runtime scratch and re-derives itself
  data = _read_cursor_store(repo_root)
  data[spec_job_markers.note_key(repo_root, asset_note)] = sha
  _write_cursor_store(repo_root, data)


def prune_dispatch_cursors(repo_root: Path, drop: Callable[[str], bool], *, dry_run: bool = False) -> list[str]:
  """
  Remove every dispatch cursor whose note key the predicate selects.

  Args:
    repo_root: Repository root holding the cursor store.
    drop: Called with each stored note key; True removes that cursor.
    dry_run: When True, report the selected keys and write nothing.

  Returns:
    The selected note keys, sorted; empty when the store is absent, unreadable, or holds no match.

  Raises:
    OSError: The rewritten store could not be written.
  """
  data = _read_cursor_store(repo_root)
  dropped = sorted(key for key in data if drop(key))

  # guard: a dry run or a store with nothing to drop leaves the file exactly as it is
  if dry_run or not dropped:
    return dropped

  # the surviving cursors replace the store through the same atomic write the stamp uses
  _write_cursor_store(repo_root, { key: value for key, value in data.items() if key not in dropped })
  return dropped


def _read_cursor_store(repo_root: Path) -> dict:
  """
  Read the whole dispatch-cursor store.

  Args:
    repo_root: Repository root holding the cursor store.

  Returns:
    The stored mapping, or an empty one when the store is absent, unreadable, or not a JSON object — the store is
    runtime scratch and re-derives itself, so it never fails a tick.
  """
  # an absent or unreadable store is the "nothing recorded yet" answer, never a failure; `ValueError` covers both a
  # JSON syntax error and bytes that are not UTF-8 text
  try:
    data = json.loads(cursor_store_path(repo_root).read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return {}
  return data if isinstance(data, dict) else {}


def _write_cursor_store(repo_root: Path, data: Mapping[str, object]) -> None:
  """
  Replace the dispatch-cursor store atomically.

  Args:
    repo_root: Repository root holding the cursor store.
    data: The whole store to serialise.

  Raises:
    OSError: The store directory could not be created or the store could not be written.
  """
  path = cursor_store_path(repo_root)
  path.parent.mkdir(parents = True, exist_ok = True)

  # write beside the target and rename over it, so a reader never observes a half-written store
  tmp = path.with_suffix(path.suffix + _CURSOR_TMP_SUFFIX)
  tmp.write_text(json.dumps(data, indent = 2, sort_keys = True) + "\n", encoding = "utf-8")
  os.replace(tmp, path)


def _read_marker_dict(frontmatter: dict, key: str) -> dict:
  """
  Parse a worker-internal key→value JSON-dict marker off the asset note's frontmatter.

  A missing or malformed marker reads as "nothing recorded yet" rather than raising, since these
  keys are never operator- or persona-authored (`SpecCoordinatorDocStateKey` and
  `SpecCoordinatorReadyStateKey`, keyed by sibling-doc basename and gate name respectively).

  Args:
    frontmatter: The asset status folder-note's parsed frontmatter.
    key: The frontmatter key to read.

  Returns:
    The parsed dict, or `{}` when the key is absent, not valid JSON, or not a JSON object.
  """
  # guard: no marker recorded yet
  if not (raw := frontmatter.get(key)):
    return {}
  try:
    parsed = json.loads(raw)
  except json.JSONDecodeError:
    return {}
  return parsed if isinstance(parsed, dict) else {}


def _read_doc_state(frontmatter: dict) -> dict:
  """
  Parse the asset note's `spec_coordinator_doc_state` marker into a basename→value dict.

  Args:
    frontmatter: The asset status folder-note's parsed frontmatter.

  Returns:
    The parsed dict, or `{}` when the key is absent, not valid JSON, or not a JSON object.
  """
  return _read_marker_dict(frontmatter, SpecCoordinatorDocStateKey.STATE)


def _resolve_doc_transition(sibling_doc: Path, frontmatter: dict, *,
                            raised_lags: Mapping[str, str] | None = None) -> tuple[str, str] | None:
  """
  Detect a `review_result` transition on one sibling doc against the asset note's own marker.

  A `review_result` equal to the recorded marker still counts as a transition while the document's stage
  lags its accepted result and that lag is not yet on the asset's stage-lag record; once the lag is on the
  record, the same verdict is a noop again.

  The sibling's commit author never enters this check (`CoordinatorTrigger.DOC_TRANSITION`'s
  own docstring) — a commit that never touches `review_result` (an operator's prose edit, a
  writer's draft, any other non-review bot commit) leaves `current == previous` and is a noop
  by construction, with no author check needed to exclude it.

  A document parked at `spec_stage: deferred` never transitions here: its verdict is recorded on
  the file and read by nobody until `lazy-spec.set-stage <doc> draft` brings it back. The commit
  that carried the verdict still reaches the owning note as an ordinary operator edit — this
  guard silences the DOC_TRANSITION arm alone, never the wake itself.

  Args:
    sibling_doc: The sibling doc's own path (the git-watch item's `path`, resolved to a file).
    frontmatter: The owning asset's status folder-note frontmatter, carrying the previously-recorded
      marker (`spec_keys.SpecCoordinatorDocStateKey.STATE`), if any.
    raised_lags: The asset's stage-lag record, from `spec_job_markers.read_stage_lag`; None reads as an
      empty record.

  Returns:
    `(basename, new_value)` when the sibling's current `review_result` differs from the recorded
    marker — including `(basename, "")` when a recorded result was cleared — or equals it while
    the sibling's stage lags the accepted result and that lag is not on the record; `None` when the
    sibling is parked, has never carried a result, or matches the marker with its stage in step or
    its lag already on the record.
  """
  basename = sibling_doc.name
  sibling_fm, _ = flip_gate.parse_frontmatter(sibling_doc.read_text(encoding = "utf-8"))

  # guard: a parked document's verdict transitions nothing until it returns to `draft`
  if str(sibling_fm.get(StageKey.STAGE, "")).strip() == Stage.DEFERRED:
    return None
  current = sibling_fm.get(SpecKey.REVIEW_RESULT)
  previous = _read_doc_state(frontmatter).get(basename)

  # guard: no result now and none ever recorded — nothing has transitioned in either direction
  if current is None and not previous:
    return None

  # a cleared result is the document re-entering review: recorded as the empty token, so the
  # next terminal value — even the same one as before — differs from the marker and re-fires
  if current is None:
    return basename, SpecCoordinatorDocStateKey.REVIEW_REOPENED

  # guard: identical to what this worker already dispatched on — a re-tick, not a transition, unless the
  # approval it dispatched on never reached the document's stage and that lag has not woken anyone yet
  if current == previous and not gate_tick.is_stage_lag_unraised(sibling_doc, raised_lags or {}):
    return None
  return basename, current


def _find_whole(member: Path) -> list[Path]:
  """
  Find the document a file is a part of, with every file on the way to it.

  Args:
    member: A file of an asset.

  Returns:
    The file itself, then its owner, the owner's owner and so on; the last one is the whole document. A name of an
    owner that is not on disk still ends the list.

  Raises:
    OSError: If a file cannot be read.
    ValueError: If a file is not UTF-8 text.
  """
  # the climb ends at a file that names no owner
  chain = [ member ]
  while chain[-1].is_file():
    path = chain[-1]
    frontmatter, _ = flip_gate.parse_frontmatter(path.read_text(encoding = "utf-8"))
    owner = str(frontmatter.get(AttachmentKey.OWNER_DOC) or "").strip()

    # guard: a file nobody owns is no part, and files that own each other have no whole
    if not owner or Path(owner).name != owner:
      break
    above = (path.parent.parent if path.stem == path.parent.name else path.parent) / owner
    if above in chain:
      break
    chain.append(above)
  return chain


def _is_member_signal_eligible(member: Path) -> bool:
  """
  Check whether one changed sibling is a path whose commits are judged as operator edits.

  A sibling under active review (`review_active: true`) is the review loop's own business — an
  operator's edit there must not wake the spec coordinator until the review ends, the moment
  `CoordinatorTrigger.DOC_TRANSITION` already covers (operator decision 2026-08-15). A member
  missing on disk is a deletion — a change no review owns, so its commits are judged like any other's.

  Args:
    member: One changed sibling-doc path.

  Returns:
    True when `member` is missing on disk, or when neither it nor any document it is a part of carries
    `review_active: true`; False when the member is under active review.
  """
  # guard: a deleted member is an edit no review owns — eligible, the author check still decides
  if not member.is_file():
    return True

  # a part of a document is under review when the document is
  return not any(
      flip_gate.is_true(flip_gate.parse_frontmatter(path.read_text(encoding = "utf-8"))[0], SpecKey.REVIEW_ACTIVE)
      for path in _find_whole(member) if path.is_file())


def _has_group_note_changed(item: dict, asset_note: Path, repo_root: Path) -> bool:
  """
  Check whether a grouped item's own `paths` names the status folder-note itself, distinct from
  its sibling members.

  The note is a path whose commits are judged as operator edits whenever the tick changed it,
  whatever the `review_active` state of any sibling — a note edit is never the review loop's
  business.

  Args:
    item: The grouped git-watch item (`paths` names every changed member, including the note
      when it changed).
    asset_note: The asset's own status folder-note path.
    repo_root: The repository root `item["paths"]` entries resolve against.

  Returns:
    True when one of `item["paths"]` resolves to `asset_note`.
  """
  resolved_note = asset_note.resolve()
  for raw in item.get(_ITEM_PATHS, []):
    # guard: a non-string entry (a malformed wire item) can't name a path
    if not isinstance(raw, str):
      continue
    if (repo_root / raw).resolve() == resolved_note:
      return True
  return False


def resolve_wake_trigger(repo_root: Path,
                         frontmatter: dict,
                         body: str,
                         item: dict,
                         markers: dict,
                         cursor: str | None) -> str | None:
  """
  Resolve the wake trigger for this tick, honoring the halt override.

  Args:
    repo_root: The repository root to run `git` in.
    frontmatter: The folder-note's parsed frontmatter.
    body: The folder-note section text (after frontmatter).
    item: The git-watch `changed_files` item for this note (`path`, `status`, `sha`,
      `author_name`, `author_email`).
    markers: The note's runtime marker entry, from `spec_job_markers.read`.
    cursor: The note's dispatch cursor, from `_read_dispatch_cursor` — bounds the
      operator-author lookback.

  Returns:
    A `CoordinatorTrigger` token, or None when nothing wakes the coordinator this tick.
  """

  # Domain(spec.lifecycle):
  # # Wake-trigger priority order
  # A coordinator wake evaluates its possible reasons to act in a fixed order, and only the
  # first one that applies is acted on this wake. First comes an explicit operator command: it
  # wins even on a paused asset, so an operator can always reach a paused asset directly even
  # though the automation around it has gone quiet. Pausing an asset silences every other
  # reason, so past the command a paused asset gets no wake. Next comes a fresh answer to a
  # question the coordinator itself asked, counted only when the answer differs from the one
  # last acted on. Then comes a background job finishing, whoever authored the commit that
  # carried it. Last comes an operator edit made recently; when none applies, nothing wakes the
  # coordinator this tick.

  # a non-empty commands section wakes the coordinator even on a halted asset — the one
  # exception to the halt override below (playbook § 1, § 7 "Commands run on halted assets too")
  if read_section_body(body, Section.COORD_COMMANDS):
    return CoordinatorTrigger.COMMAND

  # guard: halt silences every other trigger
  if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
    return None

  # a ticked question re-fires only when its content differs from the fingerprint stamped the
  # last time this worker dispatched on it (I1/I-D: retires the trigger so a destroyed removal
  # commit — the coordinator's own — can't resurrect an infinite re-dispatch loop)
  if (ticked_block := _find_ticked_question_block(body)) is not None:
    if frontmatter.get(AnsweredQuestionKey.FINGERPRINT) != compute_answer_fingerprint(ticked_block):
      return CoordinatorTrigger.ANSWER

  # a launch-checkbox job finishing wakes the coordinator whoever authored the commit that
  # carried it — the exemption is per-transition, not per-author (C3). `gate_tick` raised this
  # flag when it retired the job, so the sidecar rather than any commit's identity is what makes
  # the transition visible here; a wake this tick preempts keeps its flag for a later one.
  if markers.get(JobMarker.PENDING_WAKE) == JobMarker.JOB_DONE:
    return CoordinatorTrigger.JOB_DONE

  # a non-`@bot.` author on the item IS trigger 1 — the operator's edit only exists here once it
  # has been committed, pushed, and pulled into this checkout, so there is no dirty-tree signal
  # for this worker to read (unlike a single-checkout deployment)
  # neither the item's own author nor a recent bot-buried one was the operator
  if not _has_operator_authored_recently(repo_root, item, cursor):
    return None
  return CoordinatorTrigger.OPERATOR_EDIT


def _resolve_group_trigger(repo_root: Path,
                           frontmatter: dict,
                           body: str,
                           item: dict,
                           markers: dict,
                           members: list[Path],
                           asset_note: Path,
                           cursor: str | None,
                           *,
                           raised_lags: Mapping[str, str]) -> tuple[str | None, dict[str, str]]:
  """
  Resolve the wake trigger for a grouped git-watch item, honoring the halt override.

  Mirrors `resolve_wake_trigger`'s priority ladder (COMMAND, halt, ANSWER, JOB_DONE,
  OPERATOR_EDIT), replacing its single-sibling `sibling_doc` reasoning with one pass over every
  member path: every member resolving to a genuine `review_result` transition is collected
  (basename -> new value) rather than stopping at the first, so DOC_TRANSITION fires with the
  full set a caller can stamp in one go — no transition is dropped to a later tick just because
  another member's transition also fired this same tick.

  Args:
    repo_root: The repository root to run `git` in.
    frontmatter: The asset status folder-note's parsed frontmatter.
    body: The folder-note section text (after frontmatter).
    item: The grouped git-watch item (`dir`, `paths`, `sha`, `author_name`, `author_email`).
    markers: The note's runtime marker entry, from `spec_job_markers.read`.
    members: The group's sibling-doc member paths, excluding the status note itself.
    asset_note: The asset's own status folder-note path. Together with the members not under active
      review, it forms the set of paths whose commits are judged as operator edits, the note
      only when `item["paths"]` names it as changed.
    cursor: The note's dispatch cursor, from `_read_dispatch_cursor` — bounds the
      operator-author lookback.
    raised_lags: The note's stage-lag record, from `spec_job_markers.read_stage_lag`.

  Returns:
    A `(trigger, transitions)` pair. `trigger` is a `CoordinatorTrigger` token, or None when
    nothing wakes the coordinator this tick, among other cases when every operator commit on the
    asset since `cursor` changed only the text of its documents. `transitions` maps every sibling
    basename that transitioned to its new `review_result` value; non-empty only when `trigger` is
    `CoordinatorTrigger.DOC_TRANSITION`.
  """
  # a non-empty commands section wakes the coordinator even on a halted asset — the same
  # exception `resolve_wake_trigger` grants the single-file form
  if read_section_body(body, Section.COORD_COMMANDS):
    return CoordinatorTrigger.COMMAND, {}

  # guard: halt silences every other trigger
  if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
    return None, {}

  # a ticked question re-fires only when its content differs from the fingerprint stamped the
  # last time this worker dispatched on it
  if (ticked_block := _find_ticked_question_block(body)) is not None:
    if frontmatter.get(AnsweredQuestionKey.FINGERPRINT) != compute_answer_fingerprint(ticked_block):
      return CoordinatorTrigger.ANSWER, {}

  # a launch-checkbox job finishing wakes the coordinator whoever authored this tick's commit
  if markers.get(JobMarker.PENDING_WAKE) == JobMarker.JOB_DONE:
    return CoordinatorTrigger.JOB_DONE, {}

  # one pass over every member — every transition found is kept, not just the first
  transitions: dict[str, str] = {}
  for member in members:
    # guard: a member gone between scan and dispatch, or carrying no document type, is skipped
    # silently rather than failing the whole group resolution
    if not spec_doc_types.is_ladder_document(member):
      continue
    resolved = _resolve_doc_transition(member, frontmatter, raised_lags = raised_lags)
    if resolved is not None:
      basename, value = resolved
      transitions[basename] = value
  if transitions:
    return CoordinatorTrigger.DOC_TRANSITION, transitions

  # a review-active sibling's own edit is the review loop's business, not an operator-edit
  # signal (operator 2026-08-15): only a commit touching the note or a member NOT under active review
  # is judged, so an operator commit to a document under review never counts, whatever else the tick
  # changed; skipping this cheaply avoids the git lookback below when nothing in the group could count
  signal_paths = _find_all_signal_paths(repo_root, item, asset_note, members)
  if not signal_paths:
    return None, {}

  # neither the item's own commit nor a recent bot-buried one on the signal paths was the operator's
  if not _has_operator_authored_recently(repo_root, item, cursor, paths = signal_paths):
    return None, {}

  # an operator who changed only the text of the asset's documents gave the coordinator nothing to act on
  # (operator decision 2026-12-09)
  if _is_text_only_window(repo_root, asset_note, cursor):
    return None, {}
  return CoordinatorTrigger.OPERATOR_EDIT, {}


def _is_text_only_window(repo_root: Path, asset_note: Path, cursor: str | None) -> bool:
  """
  Check whether every operator commit on the asset since the cursor changed only the text of its documents.

  Notes:
    - Spawns `git` subprocesses to list the span's commits and read each one's changes.

  Args:
    repo_root: The repository root to run `git` in.
    asset_note: The asset's own status folder-note path.
    cursor: The note's dispatch cursor; None when nothing is recorded yet.

  Returns:
    True when the span from `cursor` to `HEAD` holds at least one operator commit on the asset's folder and each
    such commit only modified existing markdown documents of this asset, other than its status note and its
    report files, whose frontmatter is the same at `cursor` and at `HEAD`; False otherwise, including when no
    cursor is given or git cannot answer.
  """

  # Domain(spec.lifecycle):
  # # Text-only operator edits do not wake the coordinator
  # Once a tick is judged an operator edit, the coordinator looks at every operator commit on the
  # asset's folder made since the last commit it reacted to, up to the tip. An operator commit is
  # one that is not the automation's own, is not marked to be skipped by the watcher, and is not
  # a merge. The tick wakes nobody when each such commit only modified existing markdown
  # documents of this asset, and every one of those documents has a textually identical
  # frontmatter block at the last reacted-to commit and at the tip. Fixing a typo or rewording a
  # paragraph changes nothing the coordinator decides on, so it is not worth a job.
  # The status note and the code and test reports are never covered by this exemption: an edit
  # of any of them is a decision input and wakes as usual. So does a frontmatter change, an added,
  # deleted or renamed file, and a file that is not markdown. A file of a nested asset is that
  # asset's own business and is ignored here, and a document under active review belongs to the
  # review loop and is ignored as before.
  # Any doubt wakes: no recorded last reacted-to commit, or a span or file that cannot be read.
  # A tick that wakes nobody leaves the last reacted-to commit where it was, so a filtered commit
  # is judged again on every later tick, and a later commit that does wake, within the same span,
  # wakes the coordinator.

  # guard: without a cursor there is no window to compare, and a doubt wakes
  if not cursor:
    return False
  asset_dir = asset_note.parent.resolve()
  scope = [ asset_dir.relative_to(repo_root.resolve()).as_posix() ]

  # guard: a span git cannot read, or one with no operator commit to judge, wakes
  if not (shas := _query_operator_commits(repo_root, f"{cursor}..{_GIT_HEAD}", scope)):
    return False

  # one waking path in any operator commit of the span wakes the whole tick
  verdicts: dict[str, bool] = {}
  for sha in shas:
    changes = _query_commit_changes(repo_root, sha, scope)

    # guard: a commit git cannot read wakes
    if changes is None:
      return False
    for status, names in changes:
      if not all(_is_text_only_change(repo_root, asset_note, cursor, status, name, verdicts) for name in names):
        return False
  return True


def _query_operator_commits(repo_root: Path, span: str, paths: list[str]) -> list[str] | None:
  """
  Query git for the operator commits of a span that touched the given paths.

  Notes:
    - Spawns one `git log` subprocess over the span.

  Args:
    repo_root: The repository root to run `git` in.
    span: The `<from>..<to>` range to scan.
    paths: The repo-relative paths whose commits are listed.

  Returns:
    The shas, in log order, of the non-merge commits whose author email is not `@bot.`-marked and whose
    `Lazy-Watch` trailer has no value equal to `skip`; None when git cannot read the span.
  """
  logged = subprocess.run(
      [ "git", "log", "--no-merges", _WINDOW_LOG_FORMAT, span, "--", *paths ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: a span git cannot read names no commit
  if logged.returncode != 0:
    return None

  # one record per commit: the sha, the author email and the message, a bot's or a skip-marked one left out
  shas: list[str] = []
  for record in logged.stdout.split("\x1e"):
    sha, _, rest = record.partition("\x00")
    email, _, message = rest.partition("\x00")

    # guard: the leading piece before the first separator is empty, and an automated commit is no operator's
    if not sha.strip() or _BOT_MARK in email or any(
        value.lower() == _WATCH_TRAILER_SKIP for value in _parse_trailer_values(message, _WATCH_TRAILER_KEY)
    ):
      continue
    shas.append(sha.strip())
  return shas


def _query_commit_changes(repo_root: Path, sha: str, paths: list[str]) -> list[tuple[str, list[str]]] | None:
  """
  Query git for one commit's own changes under the given paths.

  Notes:
    - Spawns one `git diff-tree` subprocess with rename detection.

  Args:
    repo_root: The repository root to run `git` in.
    sha: The commit to inspect.
    paths: The repo-relative paths the changes are narrowed to.

  Returns:
    One `(status letter, names)` pair per changed file, against the commit's first parent: one repo-relative
    name, or the old and the new name of a rename or a copy; None when git cannot read the commit.
  """
  changed = subprocess.run(
      [ "git", "diff-tree", "--no-commit-id", "--name-status", "-r", "-z", "-M", "--root", sha, "--", *paths ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: a commit git cannot read has no changes to judge
  if changed.returncode != 0:
    return None

  # NUL-separated fields: a status, then one name, or two for a rename or a copy
  fields = iter(field for field in changed.stdout.split("\x00") if field)
  return [
    ( status[:1], [ next(fields, "") for _ in range(2 if status.startswith(_GIT_STATUS_PAIRED) else 1) ] )
    for status in fields
  ]


def _is_text_only_change(repo_root: Path,
                         asset_note: Path,
                         cursor: str,
                         status: str,
                         name: str,
                         verdicts: dict[str, bool]) -> bool:
  """
  Check whether one changed file of an operator commit leaves the coordinator nothing to act on.

  Notes:
    - Records a newly reached frontmatter verdict in `verdicts`.
    - Spawns `git` subprocesses to read the file's frontmatter at `cursor` and at `HEAD`.

  Args:
    repo_root: The repository root the name resolves against.
    asset_note: The asset's own status folder-note path.
    cursor: The note's dispatch cursor the frontmatter is compared at.
    status: The git change status letter of the file.
    name: The file's repo-relative name.
    verdicts: Frontmatter verdicts already reached in this window, by name; a new verdict is recorded in it.

  Returns:
    True when the file belongs to another asset, is a member under active review, is a document's separate history
    file, or is a modified markdown document of this asset, other than its status note and its reports, whose
    frontmatter is the same at `cursor` and at `HEAD`; False otherwise, including when either version cannot be read.
  """
  path = repo_root.resolve() / name
  note = asset_note.resolve()

  # a file a nested asset owns is that asset's business, judged on its own tick
  if _find_owner_status_note(path.parent, note.parent) != note:
    return True

  # a document's separate history file records what a review turned down and asks nobody for anything
  if doc_paths.is_history_file(path):
    return True

  # the status note, a report with the files of its builds, a non-markdown file and any change of the file set wake
  if path == note or status != _GIT_STATUS_MODIFIED or path.suffix != _MARKDOWN_SUFFIX \
      or _find_whole(path)[-1].name in _WAKING_REPORT_NAMES:
    return False

  # a member under active review belongs to the review loop, never an operator signal
  if path.is_file() and not _is_member_signal_eligible(path):
    return True

  # Decision: compare the frontmatter block's exact text, not the parsed mapping — a reformatted block wakes,
  # which a doubt allows, and the text needs no YAML reading that could itself fail or normalise a change away

  # a document's frontmatter is compared once per window, at the cursor and at the tip
  if name not in verdicts:
    at_cursor = _read_frontmatter_block(repo_root, cursor, name)
    verdicts[name] = at_cursor is not None and at_cursor == _read_frontmatter_block(repo_root, _GIT_HEAD, name)
  return verdicts[name]


def _read_frontmatter_block(repo_root: Path, rev: str, name: str) -> str | None:
  """
  Read a file's frontmatter block as committed at one revision.

  Notes:
    - Spawns one `git show` subprocess.

  Args:
    repo_root: The repository root to run `git` in.
    rev: The revision to read the file at.
    name: The file's repo-relative name.

  Returns:
    The file's text up to the end of its frontmatter, empty when it has none; None when git cannot read the file
    at `rev`.
  """
  shown = subprocess.run(
      [ "git", "show", f"{rev}:{name}" ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: a file missing at the revision, or a revision git does not know, has no block to compare
  if shown.returncode != 0:
    return None
  _, fm_end = flip_gate.parse_frontmatter(shown.stdout)
  return shown.stdout[:fm_end]


def _find_all_level_doc_transitions(frontmatter: dict, members: list[Path], *,
                                    raised_lags: Mapping[str, str]) -> dict[str, str]:
  """
  Collect every `review_result` transition the named level documents carry.

  Every named document is checked, so no transition that landed in the same commit is dropped to
  a later tick.

  Args:
    frontmatter: The level note's parsed frontmatter, holding the recorded document state each
      candidate value is compared against.
    members: The level documents this tick names.
    raised_lags: The level note's stage-lag record, from `spec_job_markers.read_stage_lag`.

  Returns:
    Every transitioned document's basename mapped to its new `review_result` value; empty when
    none of the named documents moved.
  """
  transitions: dict[str, str] = {}
  for member in members:
    # guard: a document gone between scan and dispatch, or not part of the level ladder, carries
    # no transition to read
    if not member.is_file() or member.name not in LevelDoc.BASENAMES:
      continue
    resolved = _resolve_doc_transition(member, frontmatter, raised_lags = raised_lags)
    if resolved is not None:
      basename, value = resolved
      transitions[basename] = value
  return transitions


def _resolve_level_trigger(repo_root: Path,
                           frontmatter: dict,
                           body: str,
                           item: dict,
                           members: list[Path],
                           cursor: str | None,
                           *,
                           raised_lags: Mapping[str, str]) -> tuple[str | None, dict[str, str]]:
  """
  Resolve the wake trigger for a level note, honoring the halt override.

  The level ladder runs the same priority order the asset ladder does (COMMAND, halt, ANSWER,
  transition, OPERATOR_EDIT), with `CoordinatorTrigger.DOC_LANDED` between the transition and the operator edit,
  minus `JobMarker.PENDING_WAKE`: no level launch checkbox ever
  queues an expert job, so `CoordinatorTrigger.JOB_DONE` has nothing to fire on. Every level
  document named in `members` is scanned for a `review_result` transition in one pass, so none
  is dropped to a later tick just because another transitioned in the same commit.

  Args:
    repo_root: The repository root to run `git` in.
    frontmatter: The level note's parsed frontmatter.
    body: The level note's section text (after frontmatter).
    item: The git-watch item for this tick.
    members: The level documents this tick names — the one changed document, every existing one
      when a declined wake is being redeemed, or empty when the tick named the note itself.
    cursor: The note's dispatch cursor, bounding the operator-author lookback.
    raised_lags: The level note's stage-lag record, from `spec_job_markers.read_stage_lag`.

  Returns:
    A `(trigger, transitions)` pair. `trigger` is a `CoordinatorTrigger` token, or None when
    nothing wakes the coordinator this tick. `transitions` maps every level-document basename
    that transitioned to its new `review_result` value; non-empty only when `trigger` is
    `CoordinatorTrigger.DOC_TRANSITION`.
  """

  # Domain(spec.lifecycle):
  # # Level wake-trigger priority order
  # A level note — the catalog root's or a product's own note — is woken for the first reason that
  # applies, in a fixed order: an explicit operator command, which gets through even when the level
  # is paused, then — unless paused — a fresh answer to a question the coordinator itself asked,
  # then a level document's review outcome changing, then a level document that has entered review
  # while the note still offers to write it, then any other operator edit. A document put into review
  # from outside the level's own ladder wakes the note whoever made the change, because the stale
  # offer to write it must come down. A level note never
  # waits on a background job of its own. An edit to a level document under active review is
  # otherwise the review's own business.

  # a non-empty commands section wakes the coordinator even on a halted level, the same
  # exception both asset-side resolvers grant
  if read_section_body(body, Section.COORD_COMMANDS):
    return CoordinatorTrigger.COMMAND, {}

  # guard: halt silences every other trigger
  if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
    return None, {}

  # a ticked question re-fires only when its content differs from the stamped fingerprint
  if (ticked_block := _find_ticked_question_block(body)) is not None:
    if frontmatter.get(AnsweredQuestionKey.FINGERPRINT) != compute_answer_fingerprint(ticked_block):
      return CoordinatorTrigger.ANSWER, {}

  # one pass over every named level document — every transition found is kept, not just the first
  transitions = _find_all_level_doc_transitions(frontmatter, members, raised_lags = raised_lags)
  if transitions:
    return CoordinatorTrigger.DOC_TRANSITION, transitions

  # a document written from below that has entered review while its `Write` row still hangs: the note is stale
  # whoever authored the commit, and the row comes down only on a wake
  hanging = review_rows.find_all_hanging_write_docs(body)
  if any(member.name in hanging and not _is_member_signal_eligible(member) for member in members):
    return CoordinatorTrigger.DOC_LANDED, {}

  # a document-only tick whose every document is under active review is the review loop's
  # business, not an operator-edit signal — the note's own tick (no members) always checks
  if members and not any(_is_member_signal_eligible(member) for member in members):
    return None, {}

  # neither the item's own author nor a recent bot-buried one was the operator
  if not _has_operator_authored_recently(repo_root, item, cursor):
    return None, {}
  return CoordinatorTrigger.OPERATOR_EDIT, {}


def _resolve_product_note_path(repo_root: Path, product_record: dict) -> Path | None:
  """
  Resolve a product record's own folder-note path (Obsidian folder-note convention).

  This is the product's level note as well as the note an asset wake reads as context: the
  folder's own name, never the product's compound-key, is what names it, so a product whose key
  differs from its directory still owns exactly one note.

  Args:
    repo_root: The repository root the product's `spec_path` is relative to.
    product_record: The owning product's settings record.

  Returns:
    The `<spec-content-root>/<spec_path>/<basename>.md` path, or None when the record carries
    no usable `spec_path`.
  """
  spec_path = product_record.get(_SPEC_PATH_KEY)

  # guard: no usable spec_path on this record
  if not isinstance(spec_path, str) or not spec_path:
    return None
  product_dir = spec_paths.spec_content_root(repo_root) / spec_path
  return product_dir / f"{product_dir.name}.md"


def _find_all_ancestor_note_paths(repo_root: Path, key: str | None) -> list[str]:
  """
  List the level notes of every product enclosing `key`'s, outermost first.

  Args:
    repo_root: The repository root the product records resolve under.
    key: The owning product's compound-key, or None when no product owns the path.

  Returns:
    Repo-relative paths of the ancestor notes that exist on disk; a registered ancestor whose
    note was never created contributes nothing and no warning.
  """
  # guard: no owning product at all — no ancestor chain to walk
  if key is None:
    return []
  paths: list[str] = []
  for ancestor_key in resolve_product.ancestor_chain(repo_root, key):
    ancestor_record = resolve_product.resolve_product_by_key(repo_root, ancestor_key) or {}
    ancestor_note = _resolve_product_note_path(repo_root, ancestor_record)
    if ancestor_note is not None and ancestor_note.is_file():
      paths.append(_to_rel_path(repo_root, ancestor_note))
  return paths


def _resolve_catalog_note_path(repo_root: Path) -> Path:
  """
  Resolve the catalog root's own level note.

  Args:
    repo_root: The repository root the spec content root is resolved under.

  Returns:
    The `<content-root>/<content-root-name>.md` path, whether or not it exists.
  """
  content_root = spec_paths.spec_content_root(repo_root)
  return content_root / f"{content_root.name}.md"


def _resolve_group_members(group_dir: Path,
                           raw_paths: list) -> tuple[list[tuple[Path, Path | None]], list[Path]]:
  """
  Resolve each member path of a grouped item exactly once, setting aside the members whose path or owner cannot be
  resolved.

  A group glob knows only a depth, never an asset boundary, so ownership is decided by the climb
  from a member's own folder up to `group_dir` (inclusive): the nearest folder whose folder-note
  carries the asset status role owns it, and a member with no such folder over it is nobody's —
  a level document of a nested product, a bare group folder's own note, or a file of an asset
  folder deleted whole. A file whose asset has moved on or off a shelf since is taken where it lies now. A member
  whose path or owner cannot be resolved is traced on stderr and never stops the other members.

  Args:
    group_dir: The group's matched directory, resolved.
    raw_paths: The item's member paths, relative to the current directory (the repo root).

  Returns:
    A pair: the resolved `(member, owner)` pairs in first-seen order, `owner` None for an unowned member; and the
    members whose path or owner could not be resolved. A non-string entry (a malformed wire item) names no path
    and is in neither.
  """
  pairs: list[tuple[Path, Path | None]] = []
  unresolved: list[Path] = []
  for raw in raw_paths:
    # guard: a non-string entry (a malformed wire item) can't name a path
    if not isinstance(raw, str):
      continue
    member = Path.cwd() / raw

    # a member whose path or owner cannot be resolved is neither owned nor an orphan — it is traced and
    # set aside in the same pass, so it never stops the other members and is never lost
    try:
      member = _follow_moved(member.resolve())
      owner = _find_owner_status_note(member.parent, group_dir)
    # waiver: the per-member boundary catches every failure type on purpose — the climb reads
    # folder-notes, and an unreadable one is that member's failure alone
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"coordinator-dispatch: {raw}: {error!r}\n")
      unresolved.append(member)
      continue
    pairs.append(( member, owner ))
  return pairs, unresolved


def _group_members_by_owner(pairs: list[tuple[Path, Path | None]]) -> dict[Path, list[Path]]:
  """
  Fold resolved `(member, owner)` pairs into a map of owner to its members.

  Args:
    pairs: Resolved `(member, owner)` pairs, `owner` None for an unowned member.

  Returns:
    A map of owning status folder-note to its members, in first-seen order; an unowned member is dropped.
  """
  owners: dict[Path, list[Path]] = {}
  for member, owner in pairs:
    # guard: no status folder-note between this member and the group dir — nobody's object
    if owner is None:
      continue
    owners.setdefault(owner, []).append(member)
  return owners


def _find_owner_status_note(start: Path, top: Path) -> Path | None:
  """
  Find the nearest status folder-note from `start` up to `top`, both inclusive.

  Args:
    start: The folder to begin at, resolved.
    top: The highest folder to look in, resolved.

  Returns:
    The first `<dir>/<dir.name>.md` carrying `spec_role: status` on the way up, or None when
    none does or `start` does not sit under `top`.
  """
  # guard: a member outside the group dir has no owner among the group's folders
  if start != top and top not in start.parents:
    return None
  for candidate in (start, *start.parents):
    note = candidate / f"{candidate.name}.md"
    if note.is_file():
      frontmatter, _ = flip_gate.parse_frontmatter(note.read_text(encoding = "utf-8"))
      if frontmatter.get(SpecKey.ROLE) == _SPEC_ROLE_STATUS:
        return note

    # the group dir was the last folder to look in
    if candidate == top:
      return None
  return None


def _resolve_owner_note(repo_root: Path, changed: Path) -> Path:
  """
  Resolve the folder-note that owns one changed document, by where the document lies.

  A document of the spec content root belongs to the catalog root's level note. A document of a registered product's
  `spec_path` belongs to that product's level note, and so does the product's release plan, `releases/plan.md`.
  Everything else follows the Obsidian folder-note convention of the directory that holds the document, whichever
  form the document has.

  Args:
    repo_root: The repository root the content root and the product records resolve under.
    changed: The changed document's own path.

  Returns:
    The owning folder-note's path, whether or not it exists.
  """
  changed_dir = doc_paths.home(changed.resolve())

  # a system document of the catalog root, in either form, belongs to the root's note
  if changed_dir == spec_paths.spec_content_root(repo_root).resolve():
    return _resolve_catalog_note_path(repo_root)

  # a system document of a product's spec path, in either form, belongs to that product's note —
  # an asset's own document resolves past this arm to the convention below
  key, record = resolve_product.resolve_product_by_path(repo_root, _to_rel_path(repo_root, changed))
  if key is not None and isinstance(record, dict):
    level_note = _resolve_product_note_path(repo_root, record)
    if level_note is not None and level_note.parent.resolve() == changed_dir:
      return level_note

  # the release plan is the product's own text, though it lies in the releases folder
  if release_plan.is_plan_file(changed):
    return _resolve_owner_note(repo_root, changed_dir)

  # every other document is owned by the note of the folder that holds it
  return changed_dir / f"{changed_dir.name}.md"


def _has_snapshot_changed(cur_ready: dict, prev_ready: dict) -> bool:
  """
  Tell whether the observed gate snapshot differs from what the ready-state marker already records.

  Args:
    cur_ready: The gate values observed this tick.
    prev_ready: The marker's recorded values; a key the marker never carried reads as false.

  Returns:
    True when at least one observed value differs from the recorded one.
  """
  return any(value != prev_ready.get(key, False) for key, value in cur_ready.items())


def _is_marker_legacy(prev_ready: dict, cur_ready: dict) -> bool:
  """
  Tell whether the recorded ready-state marker's keys differ from the keys of the snapshot observed this tick.

  A marker that was never recorded is not legacy. Callers stamp a legacy marker to the observed snapshot on that
  wake and read its missing keys as matching the observed values.

  Args:
    prev_ready: The marker's recorded values; empty when no marker was recorded.
    cur_ready: The snapshot observed this tick: `spec_design_done` and `spec_cancelled`, plus `spec_cascade_done`
      on a change.

  Returns:
    True when a marker was recorded and its keys are not exactly the observed snapshot's: one of them is missing,
    or a retired key such as `spec_develop_done` or `spec_tests_passing` is still carried.
  """
  return bool(prev_ready) and set(prev_ready) != set(cur_ready)


def _is_change_asset(repo_root: Path, asset_dir: Path, asset_type: str) -> bool:
  """
  Tell whether an asset is a change, of the shipped `change` type or of a type declared as its alias.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_dir: The asset folder.
    asset_type: The asset's declared `spec_asset_type`.

  Returns:
    True when the type is `change` or, by the owning product's declarations, an alias whose base is `change`;
    False for every other type, and for an alias whose declaration cannot be resolved.

  Raises:
    ValueError: If the merged settings cannot be read.
  """
  # the type's base, read through the owning product's own declarations, which may make any type an alias of a
  # change, exactly as the release delta reads it
  _key, record = resolve_product.effective_record_by_path(repo_root, _to_rel_path(repo_root, asset_dir))
  try:
    base = asset_types.alias_base(asset_type, record or {}) or asset_type
    return base == release_delta.CHANGE_ASSET_TYPE
  # waiver: a broken alias declaration is the audit's to report; this tick only needs to know it is no change
  except ValueError:
    return False


def wake_release_owner_on_close(repo_root: Path, release_dir: Path) -> None:
  """
  Wake the release owner of a release that was just closed.

  The owner is the outermost product in the release's chain with a `source` of its own. A release in a chain with
  no owner, or an owner whose level note was never created, wakes nothing.

  Notes:
    - The caller invokes this only after the closing commit has landed, never before.
    - A failed dispatch does not propagate; it is reported as a warning to the core error ledger, one incident per
      level note, and a later successful dispatch on the same level note closes that incident.

  Args:
    repo_root: The repository root the product records resolve under.
    release_dir: The folder of the release that was just closed; it only locates the owner.

  Raises:
    Exception: Any error the owner lookup raises; it runs outside the best-effort dispatch.
  """
  _wake_release_owner(repo_root, release_dir, trigger = CoordinatorTrigger.RELEASE_CLOSED,
                      dispatch = _dispatch_release_closed)


def wake_release_members(repo_root: Path, members: list[Path]) -> None:
  """
  Wake the coordinator of every asset a release just painted, so each one brings its own summary up to date.

  Notes:
    - The caller invokes this only after its own commit has landed, never before.
    - Each wake is best-effort on its own: a failure is reported as a warning to the core error ledger, one
      incident per member note, and never stops the next member or reaches the caller; a successful wake closes
      that member's incident.

  Args:
    repo_root: The repository root the member notes live under.
    members: The status notes of the assets the release carries, in the order they are woken.
  """

  # Domain(spec.lifecycle):
  # # A release tells every asset it carries
  # When a release takes assets in, and again when it is closed, it repaints each of them: in the release,
  # then done. Those repaints are made by the release machinery, not by the operator, so on their own they wake
  # nobody, and each asset's own summary of where it stands would keep describing the state before. The release
  # therefore tells every asset it carries, once per change and only after the change has landed, so each one
  # brings its own summary up to date. Telling one asset is independent of telling the next: a failure is noted
  # and never stops the others, and never undoes the release's own change.

  # one wake per member, each with its own incident, so one broken member never strands the rest
  for member in members:
    incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, member)}"
    try:
      coordinator_dispatch(member, {}, release_member = True)
    # waiver: best-effort boundary — the release's own commit has landed, so a failed wake is reported, not raised
    except Exception as error:
      error_report.report_marked_warning(
          repo_root, cause = PluginErrorCause.RELEASE_MEMBER_WAKE_FAILED, incident = incident,
          detail = f"{CoordinatorTrigger.RELEASE_MEMBER}: {error}",
      )
      continue

    # a wake that went through proves an earlier failure of the same member cleared
    error_report.resolve_marked(repo_root, incident)


def wake_materialized_assets(repo_root: Path, notes: list[Path]) -> None:
  """
  Wake the coordinator of every asset just materialized from an expert's proposal, or just linked to its proposal.

  Notes:
    - The caller invokes this only after its own commit has landed, never before.
    - Each wake is best-effort on its own: a failure is reported as a warning to the core error ledger, one
      incident per note, and never stops the next note or reaches the caller; a successful wake closes that
      note's incident.

  Args:
    repo_root: The repository root the notes live under.
    notes: The status notes of the materialized assets, in the order they are woken.
  """

  # Domain(spec.lifecycle):
  # # A materialized asset is woken once it exists
  # An asset born from an expert's proposal is created by the coordinator, not by the operator, so its creation
  # wakes nobody on its own, and the asset would stay a bare note: no first rows, no brief, nothing that ever
  # starts its first document. Once the asset exists, and again once an older one gets the link to the document
  # its proposal stood in, its own coordinator is told, so it hangs the asset's first rows and writes its first
  # brief, whichever product the asset belongs to. Telling one asset is independent of telling the next: a failure
  # is noted and never stops the others, and never undoes the change that created the asset.

  # one wake per note, each with its own incident, so one broken asset never strands the rest
  for note in notes:
    incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, note)}"
    try:
      coordinator_dispatch(note, {}, asset_materialized = True)
    # waiver: best-effort boundary — the materializing commit has landed, so a failed wake is reported, not raised
    except Exception as error:
      error_report.report_marked_warning(
          repo_root, cause = PluginErrorCause.ASSET_MATERIALIZED_WAKE_FAILED, incident = incident,
          detail = f"{CoordinatorTrigger.ASSET_MATERIALIZED}: {error}",
      )
      continue

    # a wake that went through proves an earlier failure of the same asset cleared
    error_report.resolve_marked(repo_root, incident)


def _dispatch_asset_approved(level_note: Path, asset_dir: Path) -> None:
  """
  Dispatch the `ASSET_APPROVED` job on the level note, naming the asset folder relative to the owner's root.

  Args:
    level_note: The release owner's level note.
    asset_dir: The asset folder whose approval or cancellation just crossed, or whose search for needed assets
      landed.
  """
  coordinator_dispatch(level_note, {},
                       asset_approved = asset_dir.resolve().relative_to(level_note.resolve().parent).as_posix())


def _dispatch_release_closed(level_note: Path, _release_dir: Path) -> None:
  """
  Dispatch the `RELEASE_CLOSED` job; the job names no asset.

  Args:
    level_note: The release owner's level note.
    _release_dir: The folder of the closed release, or of the asset no longer awaited; unused, the job carries no
      token.
  """
  coordinator_dispatch(level_note, {}, release_closed = True)


def _wake_release_owner(repo_root: Path,
                        target_dir: Path,
                        *,
                        trigger: str,
                        dispatch: Callable[[Path, Path], None]) -> None:
  """
  Resolve the release owner of a folder and run the given dispatch on its level note.

  The owner is the outermost product in the folder's chain with a `source` of its own. A folder in a chain with no
  owner, or an owner whose level note was never created, wakes nothing.

  Notes:
    - The caller invokes this only after the change itself has landed: a close after the closing commit.
    - Only the dispatch itself is best-effort: a failure does not propagate; it is reported as a warning to the core
      error ledger under the `RELEASE_OWNER_WAKE_FAILED` cause, one incident per level note, with the trigger in
      the detail. A dispatch that succeeds closes that incident if it is open.

  Args:
    repo_root: The repository root the product records resolve under.
    target_dir: The folder that locates the owner, such as the closed release's folder for a `RELEASE_CLOSED`
      job.
    trigger: The `CoordinatorTrigger` token the dispatch raises, named in the reported detail.
    dispatch: The dispatch of the job itself, called with the level note and `target_dir`.

  Raises:
    Exception: Any error the owner lookup raises; it runs outside the best-effort dispatch.
  """

  # Domain(spec.lifecycle):
  # # Upward wake to the release owner
  # The product that owns releases is told, one hop upward, in two cases. An asset's design crossing approval in
  # either direction, or the asset being cancelled or reinstated, changes what the next release would carry. A
  # release being closed successfully changes it too, because what shipped no longer waits. The product is
  # told once, so its level view stays current without polling every asset inside it. A release's own note,
  # the owner's unit of shipping, never tells the product about its own design gate, which is closed from the
  # release's creation; it tells the product only when the release itself is cancelled or reinstated.
  # The product told is the outermost one in the asset's chain that builds releases. An asset outside any
  # product, under a chain that builds no releases, or under an owner whose level note was never created
  # wakes nobody. The notification travels exactly one hop outward from the change and is never chased further.
  # The wake fires only after the change itself has safely landed, and it is best-effort: a failure telling the
  # owner never undoes the approval record or the close.

  # the owning product, then the level note of the outermost product in its chain that builds releases, both looked
  # up in the one registry the runtime dispatches from, the local overlay merged on
  registry = resolve_product.read_runtime_products(repo_root)
  key, _record = resolve_product.resolve_product_by_path(repo_root, _to_rel_path(repo_root, target_dir),
                                                         products = registry)
  level_note = _find_owner_level_note(repo_root, key, products = registry)

  # guard: no owner, or an owner without a level note, wakes nothing
  if level_note is None:
    return
  _dispatch_owner_wake(repo_root, level_note, target_dir, trigger = trigger, dispatch = dispatch)


def _find_owner_level_note(repo_root: Path, key: str | None, *, products: dict) -> Path | None:
  """
  Find the level note of the release owner above a product.

  Args:
    repo_root: The repository root the product records resolve under.
    key: The key of the product a folder belongs to; None for a folder outside any registered product.
    products: The products registry the key was attributed in, the one the runtime dispatches from.

  Returns:
    The existing level note of the outermost product in the key's chain with a `source` of its own; None when
    there is no key, no product in the chain builds releases, or the owner's level note was never created.

  Raises:
    VaultRootError: If the spec content root cannot be resolved for the owner's level note: `spec.vault_root` is
      refused, or the settings file cannot be read as a JSON object.
  """
  # guard: a folder outside any registered product has no release owner to wake
  if not key:
    return None

  # the owner, looked up in the registry the key was attributed in
  owner_key = resolve_product.find_release_owner_key(repo_root, key, products = products)

  # guard: a chain that builds no releases wakes nothing
  if owner_key is None:
    return None
  level_note = _resolve_product_note_path(repo_root, products.get(owner_key) or {})

  # guard: an owner whose level note was never created has no level coordinator to wake
  if level_note is None or not level_note.is_file():
    return None
  return level_note


def _resolve_release_hops(repo_root: Path, asset_dir: Path) -> tuple[str | None, Path | None]:
  """
  Resolve what the release hops of an asset's own tick need, ahead of the tick's first write.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_dir: The asset folder whose tick raises the hops.

  Returns:
    The key of the product the asset belongs to, None outside any registered product, and the level note of its
    release owner, None when the asset has no owner or the owner has no level note.

  Raises:
    ValueError: If the merged settings cannot be read; a `spec_paths.SettingsError` naming the settings file, also
      when no core CLI resolves.
    VaultRootError: If the spec content root cannot be resolved: `spec.vault_root` is refused, or the settings file
      cannot be read as a JSON object.
  """
  # the owning product, then its release owner's level note, both looked up in the one registry the runtime
  # dispatches from, the local overlay merged on
  registry = resolve_product.read_runtime_products(repo_root)
  key, _record = resolve_product.resolve_product_by_path(repo_root, _to_rel_path(repo_root, asset_dir),
                                                         products = registry)
  return key, _find_owner_level_note(repo_root, key, products = registry)


def _dispatch_owner_wake(repo_root: Path,
                         level_note: Path,
                         target_dir: Path,
                         *,
                         trigger: str,
                         dispatch: Callable[[Path, Path], None]) -> None:
  """
  Run a release-owner dispatch on an already resolved level note, best-effort.

  Notes:
    - A failure does not propagate; it is reported as a warning to the core error ledger under the
      `RELEASE_OWNER_WAKE_FAILED` cause, one incident per level note, with the trigger in the detail. A dispatch
      that succeeds closes that incident if it is open.

  Args:
    repo_root: The repository root the incident key is relative to.
    level_note: The release owner's level note.
    target_dir: The folder the dispatch is about, handed to `dispatch` as is.
    trigger: The `CoordinatorTrigger` token the dispatch raises, named in the reported detail.
    dispatch: The dispatch of the job itself, called with the level note and `target_dir`.
  """
  # the upward hop itself: a closed release names no asset, an approval carries the asset's folder relative to
  # the owner's root; one incident per level note folds every failed wake of that owner
  incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, level_note)}"
  try:
    dispatch(level_note, target_dir)
  # waiver: best-effort boundary — the change that raised the wake has landed, so a failed wake is reported, not
  # raised
  except Exception as error:
    error_report.report_marked_warning(repo_root, cause = PluginErrorCause.RELEASE_OWNER_WAKE_FAILED,
                                       incident = incident, detail = f"{trigger}: {error}")
    return

  # a wake that went through proves an earlier failure of the same owner cleared; with no marker, no core call
  error_report.resolve_marked(repo_root, incident)


def _wake_resolved_owner(repo_root: Path, owner_note: Path | None, asset_dir: Path) -> None:
  """
  Tell an already resolved release owner that an asset's approval, or cancellation, changed, best-effort.

  A release owner with a level note also gets the search for what the asset needs queued ahead of its wake, and the
  owners waiting for a cancelled asset are told as well. Without such an owner nothing happens.

  Args:
    repo_root: The repository root the incident key is relative to.
    owner_note: The release owner's level note, resolved before the asset's own record was written; None when
      the asset has no owner to tell.
    asset_dir: The asset folder whose approval, or whose cancellation, changed.
  """
  # guard: no owner, or an owner without a level note, wakes nothing
  if owner_note is None:
    return

  # the search for what the asset needs is queued first, so the owner already sees it running
  _queue_requires_search(repo_root, asset_dir / f"{asset_dir.name}.md")
  _dispatch_owner_wake(repo_root, owner_note, asset_dir, trigger = CoordinatorTrigger.ASSET_APPROVED,
                       dispatch = _dispatch_asset_approved)

  # a cancelled asset is awaited no more, so the products whose features needed it are told as well
  _wake_waiting_owners(repo_root, [ asset_dir / f"{asset_dir.name}.md" ])


def _queue_requires_search(repo_root: Path, note: Path) -> None:
  """
  Queue the search for the assets of other products a feature needs, best-effort.

  Notes:
    - A failure is reported as a warning to the core error ledger, one incident per note, and never raised.

  Args:
    repo_root: The repository root the product records resolve under.
    note: The asset's status note.
  """
  incident = f"{PluginIncident.REQUIRES_DISPATCH}{_to_rel_path(repo_root, note)}"
  try:
    requires_dispatch.dispatch(repo_root, note)
  # waiver: best-effort boundary — the approval has landed, so a search that cannot be queued is reported, not raised
  except Exception as error:
    error_report.report_marked_warning(repo_root, cause = PluginErrorCause.REQUIRES_DISPATCH_FAILED,
                                       incident = incident, detail = f"{error}")
    return

  # a call that went through proves an earlier failure cleared
  error_report.resolve_marked(repo_root, incident)


def _wake_waiting_owners(repo_root: Path, notes: list[Path]) -> None:
  """
  Wake the release owners whose features need assets that stopped being awaited, best-effort.

  Notes:
    - A failed lookup or wake is reported as a warning to the core error ledger and never raised.
    - A failed lookup is one incident per asset, closed by the next lookup that covers that asset.

  Args:
    repo_root: The repository root the product records resolve under.
    notes: The status notes of assets just released, or whose approval or cancellation just changed; only the
      released and the cancelled ones among them wake anyone.
  """

  # Domain(spec.lifecycle):
  # # A release that waited is told the moment it no longer waits
  # A product whose feature needs a feature of another product is told as soon as that feature is released or
  # abandoned, so its next release can be offered at once. Each waiting product is told once per change, and a
  # failure to tell one never stops the others and never undoes the change.

  # an asset still in play goes on being awaited
  settled = [ note for note in notes if is_closed(note) ]

  # guard: nobody is told about assets that are all still in play
  if not settled:
    return

  # who waits; a lookup that fails is one incident per asset, closed by the next lookup that covers the asset
  incidents = [ f"{PluginIncident.WAITING_OWNERS}{_to_rel_path(repo_root, note)}" for note in settled ]
  try:
    registry = resolve_product.read_runtime_products(repo_root)
    owners = [ _resolve_product_note_path(repo_root, registry[key])
               for key in release_delta.find_all_waiting_owners(repo_root, settled, products = registry) ]
  # waiver: best-effort boundary — the change has landed, so a failed lookup is reported, not raised
  except Exception as error:
    for incident in incidents:
      error_report.report_marked_warning(repo_root, cause = PluginErrorCause.RELEASE_OWNER_WAKE_FAILED,
                                         incident = incident, detail = f"{error}")
    return
  for incident in incidents:
    error_report.resolve_marked(repo_root, incident)

  # one wake per waiting product, each with its own incident
  for owner_note in owners:
    if owner_note is not None and owner_note.is_file():
      _dispatch_owner_wake(repo_root, owner_note, settled[0].parent, trigger = CoordinatorTrigger.RELEASE_CLOSED,
                           dispatch = _dispatch_release_closed)


def wake_waiting_owners(repo_root: Path, released: list[Path]) -> None:
  """
  Wake the release owners whose features need assets that were just released.

  Notes:
    - The caller invokes this only after its own commit has landed, never before.
    - Each wake is best-effort: a failure is reported to the error ledger and never raised.

  Args:
    repo_root: The repository root the product records resolve under.
    released: The status notes of the released assets.
  """
  _wake_waiting_owners(repo_root, released)


def report_failed_wakes(repo_root: Path, notes: list[Path], *, cause: str, detail: str) -> None:
  """
  Report notes whose coordinators could not be woken, one incident per note.

  Guarantees:
    - Never raises, so a flow reports a failed wake after its own commit without changing its outcome.
    - Each note gets an incident of its own in the `PluginIncident.WAKE` family, which a later successful wake of
      that note, or a coordinator job put in place for it, closes.

  Args:
    repo_root: The repository root the notes live under.
    notes: The notes whose coordinators were to be woken.
    cause: The `PluginErrorCause` the wakes failed under.
    detail: One line saying why they failed.
  """

  # Contract:
  # The call NEVER raises. Each note gets an incident of its own in the `PluginIncident.WAKE` family, which a later
  # successful wake of that note, or a coordinator job put in place for it, closes.

  # the family every wake reports under, so the next job queued for a note closes the note's incident
  for note in notes:
    error_report.report_marked_warning(
        repo_root, cause = cause, detail = detail,
        incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, note)}",
    )


def retry_failed_wake(repo_root: Path, incident: str) -> None:
  """
  Tell again whom a landed change has to wake, for an incident a failed lookup or a failed wake opened.

  Guarantees:
    - A lookup that goes through wakes whoever it finds and closes the incident, and so does a wake of a released or
      cancelled asset; one that fails again leaves the incident open.

  Args:
    repo_root: The repository root.
    incident: An open incident of the `WAKE`, `CLOSE_OWNER_WAKE`, `RELEASE_LOOKUP`, `WAITING_OWNERS` or
      `CASCADE_LOOKUP` family; a `WAKE` of an asset still in play is left to the asset's own next wake.

  Raises:
    spec_paths.VaultRootError: When the spec content root cannot be resolved.
  """

  # Contract:
  # A lookup that goes through wakes whoever it finds and closes the incident, and so does a wake of a released or
  # cancelled asset; one that fails again leaves the incident open.

  # the incident names its family and the place that was looked up
  family, _, subject = incident.partition(":")
  place = repo_root / subject

  # a released or cancelled asset has no wake of its own coming, so the one it is owed is raised here, the way its
  # release raises it; the call closes the incident itself, a release's own note included, which is owed none
  if f"{family}:" == PluginIncident.WAKE:
    if is_closed(place):
      wake_release_members(repo_root, [ place ])
    return

  # a target's waiting changes are looked up by its folder; the call closes the incident itself
  if f"{family}:" == PluginIncident.CASCADE_LOOKUP:
    _wake_waiting_changes(repo_root, place)
    return

  # the same holds for the open release an asset's change concerns, told whether or not it still lists the asset,
  # since the change may be the very one that took the asset out
  if f"{family}:" == PluginIncident.RELEASE_LOOKUP:
    key, _owner_note = _resolve_release_hops(repo_root, place.parent)
    _wake_open_release(repo_root, place, key = key, members_only = False)
    return

  # and for the products waiting for a released or cancelled asset
  if f"{family}:" == PluginIncident.WAITING_OWNERS:
    _wake_waiting_owners(repo_root, [ place ])
    return

  # the owner of a closed release
  try:
    wake_release_owner_on_close(repo_root, place)
  # waiver: best-effort boundary — a lookup that still fails keeps its incident open, which is the report
  except Exception as error:
    sys.stderr.write(f"coordinator-dispatch: {incident}: still failing: {error}\n")
    return
  error_report.resolve_marked(repo_root, incident)


def is_closed(note: Path) -> bool:
  """
  Tell whether an asset is released or cancelled.

  Args:
    note: The asset's status note.

  Returns:
    True when the note says so; False otherwise, and for a note that does not exist.
  """
  # guard: a note that is not there says nothing
  if not note.is_file():
    return False
  values = flip_gate.parse_frontmatter(spec_paths.read_text(note))[0]
  return any(flip_gate.is_true(values, gate) for gate in ( Gate.RELEASED, Gate.SPEC_CANCELLED ))


def wake_asset_owner(repo_root: Path, asset_dir: Path) -> None:
  """
  Wake the release owner of an asset, so it judges its next release again.

  Notes:
    - A failed dispatch does not propagate; it is reported as a warning to the core error ledger.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_dir: The asset folder.

  Raises:
    ValueError: If the merged settings cannot be read.
    VaultRootError: If the spec content root cannot be resolved.
  """
  _key, owner_note = _resolve_release_hops(repo_root, asset_dir)
  if owner_note is not None:
    _dispatch_owner_wake(repo_root, owner_note, asset_dir, trigger = CoordinatorTrigger.ASSET_APPROVED,
                         dispatch = _dispatch_asset_approved)


def _read_accepted_verdicts(repo_root: Path,
                            asset_dir: Path,
                            asset_type: str,
                            *,
                            transitions: Mapping[str, str],
                            recorded: Mapping[str, str]) -> tuple[list[Path], bool]:
  """
  Name the stage-bearing documents whose verdict this tick newly turned accepted.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_dir: The asset folder holding the documents.
    asset_type: The asset's `spec_asset_type`.
    transitions: Every transitioned document's basename mapped to its new `review_result`.
    recorded: Every document's `review_result` as it stood before this tick.

  Returns:
    The accepted documents in name order, and whether one of them is the asset's start document already standing
    approved — a re-approval. A release asset never reports a re-approval.

  Raises:
    ValueError: If the merged settings cannot be read; a `spec_paths.SettingsError` naming the settings file, also
      when no core CLI resolves.
  """
  # the asset's product, its type and its documents' types, read as the runtime dispatches from them, the local
  # overlay merged on
  registry, catalog = resolve_product.read_runtime_catalog(repo_root)
  key, record = resolve_product.effective_record_by_path(repo_root, _to_rel_path(repo_root, asset_dir),
                                                         products = registry, catalog_guidelines = catalog)
  start_name, _start_type = asset_types.start_doc(asset_type, record or {})
  accepted: list[Path] = []
  start_reapproved = False
  for name, value in sorted(transitions.items()):
    doc = doc_paths.find_named(asset_dir, name)

    # guard: only a fresh accepted verdict counts — a re-fire of the recorded one over a lagging stage is no news
    if value not in ReviewResultValue.ACCEPTED or recorded.get(name) == value or not doc.is_file():
      continue

    # the document type's declaration says whether it carries a stage
    declaration = spec_doc_types.resolve(repo_root, spec_doc_types.doc_type_of(doc), key, products = registry)

    # guard: a document whose type carries no stage is never approved, so its verdict wakes nobody
    if not (declaration and declaration.get(spec_doc_types.DocTypeFlag.STAGES)):
      continue

    # a fresh verdict on a staged document is news
    accepted.append(doc)

    # the start document standing approved before this verdict was approved once already
    if name == start_name and asset_type != ReleaseKey.ASSET_TYPE:
      doc_fm, _doc_end = flip_gate.parse_frontmatter(doc.read_text(encoding = "utf-8"))
      start_reapproved = str(doc_fm.get(StageKey.STAGE, "")).strip() == Stage.APPROVED

  # the documents in name order, and the re-approval flag of the start document
  return accepted, start_reapproved


def _is_release_member(repo_root: Path, release_note: Path, asset_note: Path) -> bool:
  """
  Tell whether a release lists an asset among its `spec_includes` members.

  Args:
    repo_root: The repository root the release's wikilinks resolve under.
    release_note: The release's status note.
    asset_note: The asset's status note.

  Returns:
    True when one of the release's wikilinks resolves to the asset's status note.
  """
  # one member resolving to the asset's own note is enough
  target = asset_note.resolve()
  return any(note.resolve() == target
             for note in release_delta.resolve_included_notes(repo_root, spec_paths.read_text(release_note)))


def _wake_open_release(repo_root: Path,
                       asset_note: Path,
                       *,
                       key: str | None,
                       members_only: bool = True) -> None:
  """
  Wake the open release of an asset's release owner with the `release-start` hop, best-effort.

  Notes:
    - A failed lookup of the release is one incident per asset, a failed wake one per release note; neither is
      raised, and the next one that goes through closes its incident.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_note: The asset's status note.
    key: The key of the product the asset belongs to, resolved before the asset's own record was written; None
      for an asset outside any registered product, which no release carries.
    members_only: True to wake the release only when its `spec_includes` lists the asset; False to wake it whether
      or not it does, for a change that moves the asset into or out of the release's delta.
  """
  # the open release of the asset's release owner, when it carries the asset or when the asset's change reaches the
  # delta; a lookup that fails is one incident per asset, closed by the asset's next lookup that goes through
  lookup_incident = f"{PluginIncident.RELEASE_LOOKUP}{_to_rel_path(repo_root, asset_note)}"
  try:
    release_note = release_delta.find_open_release(repo_root, key) if key else None
    if release_note is not None and members_only and not _is_release_member(repo_root, release_note, asset_note):
      release_note = None
  # waiver: best-effort boundary — the asset's own change has landed, so a failed lookup is reported, not raised
  except Exception as error:
    error_report.report_marked_warning(
        repo_root, cause = PluginErrorCause.RELEASE_START_WAKE_FAILED, incident = lookup_incident,
        detail = f"{CoordinatorTrigger.RELEASE_START}: {error}",
    )
    return
  error_report.resolve_marked(repo_root, lookup_incident)

  # guard: no open release is concerned by the change
  if release_note is None:
    return

  # the wake itself is one incident per release note
  incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, release_note)}"
  try:
    coordinator_dispatch(release_note, {}, release_start = True)
  # waiver: best-effort boundary — the asset's own change has landed, so a failed wake is reported, not raised
  except Exception as error:
    error_report.report_marked_warning(
        repo_root, cause = PluginErrorCause.RELEASE_START_WAKE_FAILED, incident = incident,
        detail = f"{CoordinatorTrigger.RELEASE_START}: {error}",
    )
    return
  error_report.resolve_marked(repo_root, incident)


def _find_all_waiting_changes(repo_root: Path, target_dir: Path) -> list[tuple[Path, str]]:
  """
  Find the changes whose cascade waits for the approval of a document of one target asset.

  Args:
    repo_root: The repository root the spec catalog lives under.
    target_dir: The target asset's folder.

  Returns:
    `(change note, token)` pairs in path order: every change, of the `change` type or an alias of it, that names the
    target in `spec_targets`, stands with `spec_design_done` on, `spec_cascade_done` off and `spec_cancelled` off,
    and has not listed that token in `spec_cascade_targets_done` yet.

  Raises:
    ValueError: If the merged settings cannot be read.
  """
  resolved_target = target_dir.resolve()
  waiting: list[tuple[Path, str]] = []

  # limit: walks the whole spec catalog on every accepted verdict, fine while a catalog holds hundreds of assets;
  # an index of the changes by target is the upgrade
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(repo_root)):
    dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
    here = Path(dirpath)

    # guard: a folder without its own status note holds no asset
    if f"{here.name}{_MARKDOWN_SUFFIX}" not in filenames:
      continue
    note = here / f"{here.name}{_MARKDOWN_SUFFIX}"
    text = spec_paths.read_text(note)
    frontmatter, fm_end = flip_gate.parse_frontmatter(text)
    targets = gate_tick.read_fm_list(text[:fm_end], SpecTargetsKey.TARGETS)

    # guard: only an approved, live change with its cascade still open waits for a target
    if (
        not targets
        or not flip_gate.is_true(frontmatter, Gate.DESIGN_DONE)
        or flip_gate.is_true(frontmatter, SpecCascadeKey.DONE)
        or flip_gate.is_true(frontmatter, Gate.SPEC_CANCELLED)
        or not _is_change_asset(repo_root, here, str(frontmatter.get(AssetTypeKey.TYPE) or ""))
    ):
      continue

    # the first declared token naming the target, unless the cascade already folded it
    folded = set(gate_tick.read_fm_list(text[:fm_end], SpecCascadeKey.TARGETS_DONE))
    for token in targets:
      if (found := gate_tick.target_asset_dir(here, token)) is not None and found.resolve() == resolved_target:
        if token not in folded:
          waiting.append(( note, token ))
        break
  return waiting


def _wake_waiting_changes(repo_root: Path, target_dir: Path) -> None:
  """
  Wake every change whose cascade waits for the approval of a document of one target asset, best-effort.

  Notes:
    - A failure to find the changes, or to wake one of them, is reported to the error ledger, one incident per
      target or change note, and never raised; a successful wake closes that incident.

  Args:
    repo_root: The repository root the spec catalog lives under.
    target_dir: The folder of the target asset whose document was approved.
  """

  # Domain(spec.lifecycle):
  # # A change hears when a target it waits for is approved
  # A change carries its delta into each of its targets one at a time: the target's document is rewritten and goes
  # back to review, and the change waits for that review to close approved before it checks the result and moves
  # on to the next target. The approval is a change of the target, not of the change, so whenever a document of a
  # target turns approved, every change whose cascade still waits for that target is told of it explicitly, after
  # the target's own wake has landed.
  # A change still waits for a target when it names that target among its own, its design is approved, its cascade
  # is not complete, it is not cancelled, and it has not yet finished with that target. Any other change is not
  # told.
  # The telling is a wake like any other: a halted change ignores it, and a change busy with a job keeps it for
  # later. A failure to tell one change is noted and never stops the others or undoes the approval.

  # the changes waiting for this target; a catalog that cannot be read is noted against the target
  target_incident = f"{PluginIncident.CASCADE_LOOKUP}{_to_rel_path(repo_root, target_dir)}"
  try:
    waiting = _find_all_waiting_changes(repo_root, target_dir)
  # waiver: best-effort boundary — the target's own change has landed, so a failed lookup is reported, not raised
  except Exception as error:
    error_report.report_marked_warning(
        repo_root, cause = PluginErrorCause.CASCADE_WAKE_FAILED, incident = target_incident,
        detail = f"{CoordinatorTrigger.CASCADE_TARGET_APPROVED}: {error}",
    )
    return
  error_report.resolve_marked(repo_root, target_incident)

  # one wake per change, each with its own incident, so one broken change never strands the rest
  for change_note, token in waiting:
    incident = f"{PluginIncident.WAKE}{_to_rel_path(repo_root, change_note)}"
    try:
      coordinator_dispatch(change_note, {}, cascade_target = token)
    # waiver: best-effort boundary — the target's own change has landed, so a failed wake is reported, not raised
    except Exception as error:
      error_report.report_marked_warning(
          repo_root, cause = PluginErrorCause.CASCADE_WAKE_FAILED, incident = incident,
          detail = f"{CoordinatorTrigger.CASCADE_TARGET_APPROVED}: {error}",
      )
      continue

    # a wake that went through proves an earlier failure of the same change cleared
    error_report.resolve_marked(repo_root, incident)


def _wake_on_accepted_verdict(repo_root: Path,
                              asset_dir: Path,
                              asset_note: Path,
                              *,
                              key: str | None,
                              owner_note: Path | None,
                              start_reapproved: bool,
                              owner_woken: bool,
                              release_woken: bool) -> None:
  """
  Wake the open release that carries an asset, and its release owner, after a document of the asset was approved.

  Notes:
    - The open release is woken with the `release-start` hop only when its `spec_includes` lists the asset, and
      not when a crossing this tick already woke it.
    - The release owner's level note is woken with `asset-approved` only for a re-approved start document, and
      not when a gate crossing this tick already woke it.
    - Both wakes are best-effort: a failure is reported to the error ledger and never raised.

  Args:
    repo_root: The repository root the product records resolve under.
    asset_dir: The asset folder whose document was approved.
    asset_note: The asset's status note.
    key: The key of the product the asset belongs to, resolved before the asset's own record was written.
    owner_note: The level note of the asset's release owner, resolved at the same moment; None when there is
      no owner to tell.
    start_reapproved: Whether the approved document is the asset's start document, approved once already.
    owner_woken: Whether a gate crossing this tick already woke the release owner.
    release_woken: Whether a crossing this tick already woke the open release.
  """

  # Domain(spec.lifecycle):
  # # An approval reaches the release and the product even when no gate moves
  # Approving a document again leaves every gate where it was, yet what the open release would build changed. When
  # a document of an asset the open release carries is approved, first time or again, the release is told once, so
  # it can offer a rebuild. When the asset's starting document is approved again, the product that owns releases is
  # told too, exactly as on a first approval; a first approval reaches it through the gate it closes instead, so the
  # product is never told twice. Both are told only after the asset's own wake has landed, and a failure to tell
  # either is noted and never undoes the approval.

  # the open release of the asset's release owner, woken when it carries the asset and no crossing told it already
  if not release_woken:
    _wake_open_release(repo_root, asset_note, key = key)

  # a re-approved start document crosses no gate, so the owner hears of it here unless a crossing already told it
  if start_reapproved and not owner_woken:
    _wake_resolved_owner(repo_root, owner_note, asset_dir)


def _to_rel_path(repo_root: Path, target: Path) -> str:
  """
  Render a manifest entry's repo-relative path.

  Args:
    repo_root: The repository root the entry is named against.
    target: The file or folder the bundle declares.

  Returns:
    The path relative to `repo_root`, or the target's bare name when it lies outside the repo.
  """
  # a target outside the repo has no relative form — its bare name is all the manifest can carry
  try:
    return target.relative_to(repo_root).as_posix()
  except ValueError:
    return target.name


def _resolve_coordination_rules(repo_root: Path) -> tuple[list[str], list[str]]:
  """
  Resolve the vault-wide coordination-rules doc every coordinated note reads.

  Args:
    repo_root: The repository root the configured path is relative to.

  Returns:
    A `(context, warnings)` pair: `context` holds the doc's repo-relative path when one is
    configured and resolves to a file; `warnings` names a configured path that does not.
  """
  rules_rel = (gate_dispatch.load_settings(repo_root).get(_SPEC_SECTION) or {}).get(_COORD_RULES_KEY)

  # guard: no vault-wide rules doc configured — nothing to name either way
  if not rules_rel:
    return [], []
  rules_path = repo_root / rules_rel

  # a configured path that does not resolve is a warning, never a silent drop
  if rules_path.is_file():
    return [ _to_rel_path(repo_root, rules_path) ], []
  return [], [ f"coordination rules not found: {rules_rel}" ]


# waiver: the closing parenthesis takes its own line — the return annotation does not fit beside the last
# parameter within the line limit
def _build_level_bundle(repo_root: Path,
                        level_note: Path,
                        role: str,
                        trigger: str,
                        *,
                        doc_transition: str | None = None,
                        asset_approved: str | None = None,
                        ) -> tuple[list[str], list[str], list[str], dict, str, list[str]]:
  """
  Assemble the `lazycortex-core dispatch-job` wire bundle pieces for a level-note wakeup.

  Source names the level note itself; context names the level documents, the rules layers the note's role
  needs and, on an asset-approved wake, the asset's folder, all as repo-relative paths. The playbook rides the
  bundle as a protocol reference, and the guidelines are named in the payload for core to cut into pieces when
  it queues the job. A declared guideline path that does not resolve is reported among the bundle's warnings.

  Args:
    repo_root: The repository root the CLI resolves settings and its own binary against.
    level_note: The level folder-note path — a product's own or the catalog root's.
    role: The note's `spec_role` value, which selects both the rules layers and the playbook.
    trigger: The `CoordinatorTrigger` token this wakeup resolved to.
    doc_transition: The level-document basename that transitioned, when `trigger` is
      `CoordinatorTrigger.DOC_TRANSITION`; folded into `payload["doc"]`. None otherwise.
    asset_approved: The owner-relative path token of the asset whose approval or cancellation raised this wake,
      when `trigger` is `CoordinatorTrigger.ASSET_APPROVED`; folded into `payload["asset"]`. None otherwise.

  Returns:
    A `(source, context, warnings, payload, dedup_key, protocols)` tuple, where `source` and
    `context` are repo-relative path manifests and `protocols` names the level playbook the
    dispatched job reads on top of the dispatching routine's own. `payload["kind"]` is the note's
    role; `payload["product"]`, `payload["guidelines"]`, `payload["doc"]`, `payload["asset"]` and
    `payload["warnings"]` each appear only when they carry something.
  """
  relative = _to_rel_path(repo_root, level_note)
  source = [ relative ]
  context: list[str] = []
  warnings: list[str] = []

  # the level ladder's own documents, in writing order — only the ones written so far
  level_dir = level_note.parent
  for basename, _doc_type, _gate in LevelDoc.CHAIN:
    doc = doc_paths.locate(level_dir, basename)
    if doc.is_file():
      context.append(_to_rel_path(repo_root, doc))

  # the rules layers, chosen by role: a product reads the catalog root above it and its own
  # product guidelines; the catalog root reads every product note below it instead
  product_record: dict = {}
  guideline_paths: list[str] = []
  if role == SpecValue.ROLE_PRODUCT:
    _key, record = resolve_product.effective_record_by_path(repo_root, relative)
    product_record = record or {}
    catalog_note = _resolve_catalog_note_path(repo_root)
    if catalog_note.is_file():
      context.append(_to_rel_path(repo_root, catalog_note))

    # the ancestor products' level notes, outermost first — the same layer a nested product's
    # own asset reads before its own note (lazy-spec.coordination-playbook § 3)
    context.extend(_find_all_ancestor_note_paths(repo_root, _key))
    guideline_paths, guideline_warnings = gate_dispatch.collect_guideline_paths(
        repo_root, product_record, _COORDINATOR_ROLE,
    )
    warnings.extend(guideline_warnings)
  else:
    for key, record in resolve_product.load_products(repo_root).items():
      # guard: a malformed product record names no note to read
      if not isinstance(record, dict):
        continue

      # guard: a nested product is its parent's child, never the catalog root's
      if resolve_product.ancestor_chain(repo_root, key):
        continue
      product_note = _resolve_product_note_path(repo_root, record)
      if product_note is not None and product_note.is_file():
        context.append(_to_rel_path(repo_root, product_note))

    # the catalog root stands above every product, so only the catalog-wide guidelines reach it
    guideline_paths, guideline_warnings = gate_dispatch.collect_guideline_paths(
        repo_root, { _GUIDELINES_KEY: resolve_product.load_catalog_guidelines(repo_root) },
        _COORDINATOR_ROLE,
    )
    warnings.extend(guideline_warnings)

  # the approved (or cancelled) asset's own folder, named in context, so the owner's coordinator reads the start
  # document that just crossed
  if asset_approved is not None:
    approved_dir = resolve_product.resolve_asset_token(level_note.parent, asset_approved)
    if approved_dir is None:
      warnings.append(f"approved asset not found: {asset_approved}")
    else:
      context.append(_to_rel_path(repo_root, approved_dir))

  # the vault-wide coordination-rules doc, the same layer an asset wake reads
  rules_context, rules_warnings = _resolve_coordination_rules(repo_root)
  context.extend(rules_context)
  warnings.extend(rules_warnings)

  # the level playbook, resolved off the type registry by role the same way an asset type
  # resolves its own — a reference the agent reads at spawn time, never a file the pump copies
  playbook = asset_types.playbook_ref(role, product_record)
  protocols = [ playbook ] if playbook else []

  # dedup key scoped to this note, the same shape the asset ladder uses — one coordinator job
  # per note, regardless of which trigger woke it
  # waiver: payload wire-key literals, single-source alongside `_build_bundle`'s own — this dict
  # IS the wire schema, not a reusable domain key
  payload: dict[str, object] = { "kind": role, "trigger": trigger }

  # the owning product's record, so the persona reads product config off the wire; the catalog
  # root has no product of its own and omits the field entirely
  if product_record:
    # waiver: payload wire-key literal, same wire-schema dict as the literals above
    payload["product"] = product_record

  # guidelines are named by path; core cuts the files into pieces when it queues the job
  if guideline_paths:
    payload[gate_dispatch.PayloadKey.GUIDELINES] = guideline_paths

  # doc field is only meaningful for a DOC_TRANSITION wake — every other trigger omits it
  if doc_transition is not None:
    # waiver: payload wire-key literal, same wire-schema dict as the literals above
    payload["doc"] = doc_transition

  # asset field names the approved or cancelled asset on an ASSET_APPROVED wake, the same key
  if asset_approved is not None:
    # waiver: payload wire-key literal, same wire-schema dict as the literals above
    payload["asset"] = asset_approved

  # an unresolved context path is visible to the dispatched job itself, not only to the caller
  if warnings:
    # waiver: payload wire-key literal, same wire-schema dict as the literals above
    payload["warnings"] = warnings

  # the assembled manifests, the payload, and the per-note dedup key the guard is scoped by
  return source, context, warnings, payload, gate_dispatch.coordinator_dedup_key(relative), protocols


def _build_bundle(repo_root: Path,
                  asset_dir: Path,
                  asset_note: Path,
                  fm_text: str,
                  trigger: str,
                  *,
                  doc_transition: str | None = None) -> tuple[list[str], list[str], list[str], dict, str]:
  """
  Assemble the `lazycortex-core dispatch-job` wire bundle pieces for a coordinator wakeup.

  Source names the note itself; context names the documents and folders the coordinator needs to read, all as
  repo-relative paths the pump checks for existence when it claims the job and the expert reads in place from
  its working directory. The `decisions.md` registries ride in the payload as paths the expert reads in place the
  same way, while the guidelines are named in the payload for core to cut into pieces when it queues the job. A
  declared path that does not resolve to a file becomes a warning string the caller reports, never
  a silent drop; a container folder with no folder-note and a missing `decisions.md` are the exceptions and never
  warn.

  Args:
    repo_root: The repository root the CLI resolves settings and its own binary against.
    asset_dir: The asset folder holding the status folder-note.
    asset_note: The status folder-note path.
    fm_text: The folder-note's frontmatter block text (for list-typed key reads).
    trigger: The `CoordinatorTrigger` token this wakeup resolved to.
    doc_transition: The sibling-doc basename that transitioned, when `trigger` is
      `CoordinatorTrigger.DOC_TRANSITION`; folded into `payload["doc"]` so the coordinator knows
      which sibling to walk first. None for every other trigger.

  Returns:
    A `(source, context, warnings, payload, dedup_key)` tuple, where `source` and `context` are
    repo-relative path manifests. `payload["product"]` always
    carries the asset's owning product's effective record (`{}` when the asset has none) —
    every undeclared inheritable key already resolved from its ancestors, so the coordinator
    persona reads product-level config straight off the wire instead of re-resolving it.
    `payload["guidelines"]` names the guideline files core cuts into pieces and `payload["decisions"]`
    the files the expert reads in place, each omitted when nothing resolved.
    `warnings` is also folded into `payload["warnings"]` when non-empty, so an
    unresolved context path (e.g. an unresolvable `spec_targets` token) is visible to the
    dispatched job itself, not only to the caller's own report (I11).
  """
  relative = _to_rel_path(repo_root, asset_note)

  # source is always the note itself, named by the path the expert reads in place
  source = [ relative ]
  context: list[str] = []
  warnings: list[str] = []

  # the owning product's key and effective record, resolved from the asset's folder path
  _key, product_record = resolve_product.effective_record_by_path(repo_root, _to_rel_path(repo_root, asset_dir))
  product_record = product_record or {}

  # the ancestor products' level notes, outermost first — a nested product's asset reads the
  # rules of every product enclosing it before its own (lazy-spec.coordination-playbook § 3)
  context.extend(_find_all_ancestor_note_paths(repo_root, _key))

  # the asset's own product note, appended last of the two so it lands closest to the asset
  product_note = _resolve_product_note_path(repo_root, product_record)
  if product_note is not None and product_note.is_file():
    context.append(_to_rel_path(repo_root, product_note))
  # a resolved product with a still-missing folder-note is a warning; no owning product at all
  # (product_record still `{}`) is not — there is nothing declared to have gone missing
  elif product_record:
    warnings.append(f"product folder-note not found: {product_record.get(_SPEC_PATH_KEY)}")

  # the container chain itself, anchored on the product's own spec-path root
  if isinstance(spec_path := product_record.get(_SPEC_PATH_KEY), str) and spec_path:
    product_dir = spec_paths.spec_content_root(repo_root) / spec_path

    # an asset dispatched from outside its own product's tree has no container chain to walk
    if product_dir in asset_dir.parents:
      containers = [ ancestor for ancestor in asset_dir.parents if product_dir in ancestor.parents ]
      for container in reversed(containers):
        container_note = container / f"{container.name}.md"
        if container_note.is_file():
          context.append(_to_rel_path(repo_root, container_note))

  # every declared spec_targets asset's own folder, named by its repo-relative path — the folder
  # rather than the note alone, so the pump lands it under a path-derived bucket name and two assets
  # in the same product sharing a slug (`auth` at the root and `bugs/auth`) stay apart in the
  # bucket (I10)
  for token in gate_tick.read_fm_list(fm_text, SpecTargetsKey.TARGETS):
    target_dir = gate_tick.target_asset_dir(asset_dir, token)

    # guard: a declared target token that resolves to no existing asset folder is a warning,
    # never a hard failure of the whole context fold-in
    if target_dir is None:
      warnings.append(f"spec_targets not found: {token}")
      continue
    context.append(_to_rel_path(repo_root, target_dir))

  # every declared source-request wikilink, resolved to its file
  for raw in gate_tick.read_fm_list(fm_text, _SPEC_SOURCE_REQUESTS):
    # strip the list-write quoting first, then the `|display` gloss, then the `[[...]]` brackets
    # — each layer wraps the one before it, so unwrapping out of order leaves stray characters
    pure = raw.strip().strip('"').strip("'").split("|")[0].strip("[]")
    req_path = spec_paths.resolve_wikilink(pure, repo_root)
    if req_path.is_file():
      context.append(_to_rel_path(repo_root, req_path))
    else:
      warnings.append(f"source request not found: {pure}")

  # the vault-wide coordination-rules doc (lazy-spec.config-protocol.md), when configured
  rules_context, rules_warnings = _resolve_coordination_rules(repo_root)
  context.extend(rules_context)
  warnings.extend(rules_warnings)

  # coordinator-role, asset-type and wildcard guidelines, same lookup `gate_dispatch` uses for
  # checkbox jobs — named in the payload rather than staged into the bucket, since the expert
  # reads the real files
  guideline_paths, guideline_warnings = gate_dispatch.collect_guideline_paths(
      repo_root, product_record, _COORDINATOR_ROLE, asset_type = asset_types.type_of(asset_note),
  )
  warnings.extend(guideline_warnings)

  # the asset's and owning product's decisions registries — named beside the guideline lookup
  # rather than folded into it, since they go to every dispatched role uniformly; a missing
  # decisions.md is normal (lazily created) and never a warning, so nothing here extends `warnings`
  decisions_paths = gate_dispatch.collect_decisions_paths(repo_root, asset_dir, product_record)

  # dedup key scoped to this asset + the coordinator's own fixed label — one coordinator job
  # per asset, regardless of which trigger woke it
  # waiver: payload wire-key literal, single-source alongside every other "payload[...]" literal
  # below — this dict IS the wire schema, not a reusable domain key
  payload: dict[str, object] = {
      "kind": "coordinator", "trigger": trigger, "asset": relative, "product": product_record,
  }

  # guidelines and decisions are named by path: core cuts the guideline files into pieces when it queues the job, and
  # the expert reads the decisions registries in the tree
  if guideline_paths:
    payload[gate_dispatch.PayloadKey.GUIDELINES] = guideline_paths
  if decisions_paths:
    payload[gate_dispatch.PayloadKey.DECISIONS] = decisions_paths

  # doc field is only meaningful for a DOC_TRANSITION wake — every other trigger omits it
  if doc_transition is not None:
    # waiver: payload wire-key literal, same wire-schema dict as the literals above
    payload["doc"] = doc_transition

  # the job itself is told which of its context paths did not resolve, so the coordinator persona can see what it
  # is missing
  if warnings:
    # waiver: payload wire-key literal, same wire-schema dict as the "kind"/"trigger"/"asset"/"doc" literals above
    payload["warnings"] = warnings
  return source, context, warnings, payload, gate_dispatch.coordinator_dedup_key(relative)


def _commit(asset_dir: Path, asset_note: Path, subject: str) -> None:
  """
  Commit the rewritten status folder-note under this worker's own bot identity.

  Nothing is committed when the asset is not inside a git repository; the operator's staged
  entries never ride into the commit.

  Args:
    asset_dir: The asset folder, locating the enclosing repository.
    asset_note: The status folder-note path that was just rewritten.
    subject: The commit subject line.

  Raises:
    subprocess.CalledProcessError: If the commit fails, or git fails inside a repository while the repository is
      looked up; such a failure is never read as "no repository".
    OSError: If git cannot be run inside a repository while the repository is looked up.
  """
  repo = flip_gate.find_repo_top(asset_dir)

  # guard: asset is not inside a git repository — skip commit; a git failure inside one raised above
  if repo is None:
    return

  # commit under the dedicated bot identity by explicit pathspec, its icon repaint folded in, so the tree is
  # clean for the next daemon iteration while a populated index (e.g. the operator's recover.py triage,
  # `git stash push -u`) neither rides along nor gets the note's content written into it
  flip_gate.commit_paths(
      repo, [ asset_note ],
      author_name = _DISPATCH_AUTHOR_NAME, author_email = _DISPATCH_AUTHOR_EMAIL, subject = subject,
  )


def _cancel_incident(expert: str, job_id: str) -> str:
  """
  Name the error-ledger incident of a queued job that could not be cancelled.

  Args:
    expert: The job's dispatched expert name.
    job_id: The job's id.

  Returns:
    The incident key, `spec-job-cancel:<expert>/<job_id>`.
  """
  return f"{PluginIncident.JOB_CANCEL}{expert}/{job_id}"


def close_settled_cancel_incidents(repo_root: Path) -> None:
  """
  Close every remembered cancel-failure incident whose job has ended or whose bundle is gone.

  A job still queued or running keeps its incident open until a later call settles it.

  Guarantees:
    - Never raises: an incident whose job state cannot be read stays open and is named on stderr, and the
      remaining incidents are still handled.

  Notes:
    - An unreadable job state is also reported to the error ledger as a warning under the cause
      `CANCELLED_JOB_STATE_UNREADABLE`, one incident per job, remembered as open. A later call that reads that
      job's state closes that incident, whether or not the job's cancel incident is still open.

  Args:
    repo_root: The repository root holding the job queue and the remembered incidents.
  """

  # Contract:
  # The call NEVER raises: an incident whose job state cannot be read stays open and is named on stderr, and the
  # remaining incidents are still handled.

  # the jobs either family names: a cancel failure closed by another path must not strand the unread state beside it
  jobs = {
      incident[len(family):] for family in ( PluginIncident.JOB_CANCEL, PluginIncident.JOB_STATE )
      for incident in error_report.find_all_open_incidents(repo_root, family)
  }
  for job in sorted(jobs):
    incident = f"{PluginIncident.JOB_CANCEL}{job}"
    expert, _, job_id = job.rpartition("/")
    state_incident = f"{PluginIncident.JOB_STATE}{job}"

    # guard: a job that reached a terminal marker no longer waits to be cancelled, and one whose bundle is gone
    # never will; a job whose state cannot be read is unknown, so its matter stays open for a later call and the
    # skip itself goes to the error ledger
    try:
      settled = (
          not gate_tick.has_job_bundle(repo_root, expert, job_id)
          or gate_tick.find_active_job_marker(repo_root, expert, job_id) is not None
      )
    except OSError as error:
      sys.stderr.write(f"coordinator-dispatch: {incident}: job state unreadable, left open: {error}\n")
      error_report.report_marked_warning(repo_root, cause = PluginErrorCause.CANCELLED_JOB_STATE_UNREADABLE,
                                         incident = state_incident, detail = f"{error}")
      continue

    # a state that read proves an earlier skip of the same job cleared; a settled job closes its cancel incident
    error_report.resolve_marked(repo_root, state_incident)
    if settled:
      error_report.resolve_marked(repo_root, incident)


def _has_group_wake(frontmatter: dict,
                    body: str,
                    members: list[Path],
                    *,
                    raised_lags: Mapping[str, str],
                    operator_signal: bool,
                    basenames: frozenset[str] | None = None) -> bool:
  """
  Check whether a tick carries a signal that a coordinator still has to act on.

  Counts only changes a coordinator has not yet acted on: operator input, pending coordinator
  commands and answers, and review-state movement of member documents. A tick of bot-authored
  changes that carry none of these signals returns False.

  Args:
    frontmatter: The asset status folder-note's parsed frontmatter.
    body: The folder-note section text (after frontmatter).
    members: The sibling-doc paths to check for a `review_result` transition — `[sibling_doc]`
      on a sibling-item tick, the group's member paths on a grouped tick, or `[]` on the plain
      status-note tick (which has no siblings of its own to scan).
    operator_signal: Whether this tick's own commit counts as an operator edit, as the caller judged it for the
      tick's shape.
    basenames: The level ladder's closed document set, on a level note; None on an asset, where
      a member is scanned for a transition when it carries a `spec_doc_type`
      (`spec_doc_types.is_ladder_document`).
    raised_lags: The note's stage-lag record, from `spec_job_markers.read_stage_lag`.

  Returns:
    True when a `# Coordinator commands` section is non-empty, a coordinator-attributed ticked
    question differs from its recorded fingerprint, any member's `review_result` differs from
    what this worker last recorded for it or lags its stage with no wake on the stage-lag record, or
    `operator_signal` is True.
  """

  # Decision: probe the front of the trigger ladder without the halt override or the pending-wake short-circuit,
  # not the full ladder — a busy job has no wake to preempt yet, and a halt governs dispatch, never the record
  # that something happened while the job ran

  # an operator command waiting in `# Coordinator commands` is always worth a wake
  if read_section_body(body, Section.COORD_COMMANDS):
    return True

  # a ticked coordinator question counts only when its answer differs from the recorded fingerprint,
  # so an answer the coordinator already consumed never wakes it again
  if (ticked_block := _find_ticked_question_block(body)) is not None:
    if frontmatter.get(AnsweredQuestionKey.FINGERPRINT) != compute_answer_fingerprint(ticked_block):
      return True

  # a tracked member whose `review_result` moved since this worker last recorded it is a wake
  for member in members:
    if spec_doc_types.is_ladder_document(member, basenames) \
        and _resolve_doc_transition(member, frontmatter, raised_lags = raised_lags) is not None:
      return True

  # otherwise only an operator edit the caller judged is a wake
  return operator_signal


def _strip_legacy_pending(fm_text: str) -> str:
  """
  Remove the retired frontmatter pending-note keys from an old install's note.

  `spec_coordinator_pending_edit` / `spec_coordinator_pending_doc` predate the sidecar-declined
  migration (`JobMarker.PENDING_WAKE`) — a note still carrying either is stale state from a
  worker version that no longer exists, cleaned up opportunistically on the next write rather
  than through a dedicated migration pass.

  Args:
    fm_text: The frontmatter block text (including its opening/closing `---` fences).

  Returns:
    `fm_text` with both legacy keys deleted; a no-op when neither is present.
  """
  fm_text = gate_tick.del_fm_key(fm_text, _LEGACY_PENDING_EDIT_KEY)
  return gate_tick.del_fm_key(fm_text, _LEGACY_PENDING_DOC_KEY)


# waiver: one tick function walks the whole trigger ladder end to end; splitting it would
# scatter one coherent decision across several functions sharing the same mutable snapshot
def coordinator_dispatch(asset_note: Path,  # pylint: disable=too-many-branches
                         item: dict,
                         *,
                         sibling_doc: Path | None = None,
                         group_members: list[Path] | None = None,
                         level_doc: Path | None = None,
                         asset_approved: str | None = None,
                         release_start: bool = False,
                         release_closed: bool = False,
                         release_member: bool = False,
                         swept_wake: bool = False,
                         state_recheck: bool = False,
                         cascade_target: str | None = None,
                         asset_materialized: bool = False) -> dict:
  """
  Detect operator activity on one coordinated folder-note and dispatch its expert when it wakes.

  The note's own `spec_role` picks the persona: an asset's status note dispatches
  `spec.asset-coordinator`, a product's or the catalog root's level note dispatches
  `spec.catalog-coordinator` on the level ladder instead. Everything around the dispatch — the
  one-active-job guard, the dispatch cursor, the marker sidecar, the commit identity — is keyed
  by note path and behaves identically for both.

  At most one coordinator job runs per asset at a time. A wake-worthy signal that arrives while one is already
  running, and that the running job's own read does not cover, is remembered rather than acted on immediately, and
  is redeemed once the job finishes by resolving triggers fresh against the asset's current state — honoring the
  same halt override every other trigger respects. A fresh wakeup queues the job, commits under
  this worker's own bot identity whenever doing so actually changes the note, and only after that
  commit stamps the asset's job marker in the sidecar and records the item on the dispatch cursor.

  A finished job that left an approved document at the draft stage wakes the coordinator once more
  over that document; a finish of another job over the same lag opens one incident and wakes nobody. A retry over
  the same finished job, after a failed clear of its marker, neither wakes again nor reports. A wake dispatched over
  a lagging document counts its lag as already woken. A finished job found on arrival is retired first; a dead one
  leaves no mark on the note, since the core error ledger already holds its death. The job stays tracked until the
  stage-lag commit of a job that completed has landed. What a fresh dispatch could not hand its job, such as a
  guideline that does not resolve, opens an incident of the note, and a dispatch that lacked nothing closes it. A
  retired job whose note still holds a ticked launch row raises the `tick-pending` wake flag in the write that clears
  its marker, replacing a raised `declined` wake flag, and the same call redeems it, unless a `job-done` wake is
  already raised, a launch job is in flight, the note is halted or cancelled, or the retired job was itself woken by
  `tick-pending`. Any dispatch consumes a raised `tick-pending` flag.

  When `sibling_doc` is given, this is a sibling-item tick: the wake is decided by the sibling's
  own `review_result` changing rather than by `item`'s commit against `asset_note`, honoring the
  same halt override every other trigger respects (`lazy-spec.coordination-playbook.md` § 1).

  Guarantees:
    - At most one coordinator job runs against a given note at a time; a wake that arrives while
      one is still active never dispatches a second job for that note until the running one
      finishes.
    - Writes and commits the status folder-note in its final write only when the produced text
      differs from the note's bytes as the call last read them, at its start or after the commit
      that retired a finished coordinator job; a wake that changes nothing leaves the note
      byte-identical and creates no commit. The write covers a retired (stale) trigger too, under
      the same condition. A call that
      resolves no trigger writes the note only to record a gate-state stamp, and writes nothing
      when none is owed.
    - On the wake of an asset's status note, the context handed to a dispatched job lists the
      product and folder-note rule layers outermost first, so the layer closest to the asset lands
      last among them: ancestor products' level notes, the owning product's note, then container
      folder-notes shallowest first; a container without a folder-note contributes no entry and
      no warning.
    - Everything the release hops need, the asset's product key and its release owner's level note, is resolved
      before the tick records a gate crossing, stamps the note or queues a job; when that lookup raises, the call
      raises with the gate crossing unrecorded (no ready-state or doc-state stamp, no commit of it) and the
      tick's job unqueued, so a retry observes the same crossing. What the call already did to retire a finished
      coordinator job (the commit of its stage-lag note, its cleared tracking marker, its
      retired bundle, a wake flag or stage-lag record the stage-lag step wrote, the `tick-pending` wake flag raised
      as the job was let go) may stand.
    - A finished coordinator job's tracking marker is cleared only after the stage-lag note its ending owes is
      committed; when that commit fails the call raises and the job stays tracked, so the next tick finds it again.
      The note is back to the text it had; when putting it back fails too, the commit's own error still propagates
      and the note keeps the uncommitted text.
    - No `# History` line is written.
    - Nothing durable outlives a failed note commit. When the commit of any note write of the call fails, the call
      raises with the note back to the text it had. When putting the note back fails too, the commit's own error
      still propagates, with the restore failure attached to it as a note and named on stderr, and the note keeps
      the uncommitted text, which the retry reads as already recorded. When it is the final write of a dispatching
      call, also with no coordinator job tracked, no pending wake consumed, the dispatch cursor not moved, no bundle
      matched as already finished retired, no stage-lag wake recorded for the document the dispatch fired over, and
      no hop dispatched, so that, once the note is back, the retry meets the same trigger and the same crossing.
      A job this call queued is cancelled on a best-effort basis: when the cancel succeeds the job's dedup key is
      free and the retry queues afresh; when it fails the job stays queued with no marker and the retry joins it,
      or retires it if it has finished by then, so no second job is queued. A failed cancel is named on stderr and
      reported to the error ledger with the cause `queued-job-cancel-failed`, while the commit's own error still
      propagates. That report opens an incident remembered per job. A call closes it for a job it finds tracked, and
      for a job it joins only once the job is really tracked or retired as stale: when the record that tracks it
      raises, the incident stays open. Every call also begins by closing the incident of a job that has reached a
      terminal marker or whose bundle is gone. That sweep never raises: an incident whose job state cannot be read
      stays open and is named on stderr, and the other incidents are still handled. While the job is still queued or
      running and untracked, the incident stays open. A job the call merely joined is never cancelled.
    - The hops (release owner, open release, accepted verdict) run whenever the change that raises them was durably
      recorded, after the commit of the final write of a dispatching call, and the first two after the stamp commit
      of a call that resolves no trigger. When the runtime record that follows the commit (stale bundle retirement,
      job marker, wake, cursor, stage-lag record) raises, the hops still run and that error then propagates.
    - A state recheck answers `dispatched` only when a coordinator job for the note is queued and unfinished after
      the call, whether the call queued it or joined one already queued; every other answer leaves no recheck
      pending (`noop` for a halted or busy note, `refused` for any note that is not an asset's status note,
      `dispatch-stale` for a dedup hit on a finished job).
    - A state recheck that finds the note's coordinator job queued or running remembers nothing to redeem
      afterwards: no wake flag is kept, so the finished job is never followed by a second job for the same recheck.
    - A cascade wake on a note that is not a change answers `refused` and dispatches nothing; on a halted change it
      answers `noop`; on a change busy with a job it is kept as a declined wake and redeemed once that job finishes.

  Notes:
    - A call that puts a coordinator job in place for the note closes the incident an earlier failed wake of the
      note opened.
    - A raise here does not lose the wake it carried: a non-zero exit from this CLI invocation is caught by
      `dispatch_git`'s command shape, which records the item and retries it, ahead of any fresh item, on the next
      tick — self-healing until the exception stops recurring, or the item's sha becomes unreachable, in which
      case it is dropped instead of replayed. A raise before the commit of the final write leaves the runtime
      record of the wake unwritten; one after it leaves the note committed and that record partly written, as
      `Raises` lists.
    - A call on an asset of any type but `release` whose `Gate.DESIGN_DONE` or
      `Gate.SPEC_CANCELLED` changed value dispatches one job on the level note of the product that
      owns releases; on a `release` note only a changed `Gate.SPEC_CANCELLED` does, and a changed
      `Gate.DESIGN_DONE` dispatches nothing upward. That side effect runs only after this asset's
      own dispatch has landed, and never propagates a failure of its own back to the caller (N2).
    - That edge does not require a trigger to have resolved on the asset itself: both gates are
      normally flipped by a bot-authored commit that wakes nothing on the asset, so the crossing
      is evaluated before the no-trigger exit, recorded on the note, and dispatched onward from
      that exit too.
    - A changed `Gate.SPEC_CANCELLED` on an asset that is not a release also wakes the open release whose
      `spec_includes` lists it, with the `release-start` hop, since a member's cancellation changes what that
      release builds. When the asset's `Gate.DESIGN_DONE` is closed, or was closed in the recorded snapshot, the
      open release is woken whether or not it lists the asset. The wake is best-effort, runs only after this
      asset's own dispatch has landed, and runs on the no-trigger exit too; a failure is reported to the error
      ledger and never raised to the caller.
    - On a change (the `change` type or an alias of it) the snapshot also tracks `SpecCascadeKey.DONE`. A changed
      value while `Gate.DESIGN_DONE` is closed wakes the open release of the asset's release owner with the
      `release-start` hop, whether or not it lists the asset, the same best-effort way; it wakes no release owner.
    - A changed `Gate.SPEC_CANCELLED` on a note that is not a level note, in either direction,
      also wakes the note's own coordinator with `CoordinatorTrigger.OPERATOR_EDIT` whoever
      authored the commit, when no other trigger resolved for the tick and the note is not
      halted. A changed `Gate.DESIGN_DONE` alone dispatches no job on the asset itself.
    - On a sibling-item tick, a sibling document of a stage-bearing type whose `review_result` newly turns
      accepted (`approved` or `approved-with-concerns`), and whose DOC_TRANSITION wakes the asset, also wakes
      the open release whose `spec_includes` lists the asset, with the `release-start` hop, once per tick. That
      wake runs only after the asset's own dispatch has landed, fresh or stale.
    - When that accepted document is the asset's start document already at stage `approved` (a re-approval) on
      an asset that is not a release, the release owner's level note is also woken with `asset-approved`,
      unless a gate crossing this tick already woke it. A re-approval crosses no gate, so this is the only
      route by which the owner hears of it.
    - Both wakes are best-effort: a failure is reported to the error ledger and never raised to the caller.
    - On the tick of an asset whose document turned accepted, every change whose cascade waits for that asset is
      woken with `cascade_target`, after the asset's own dispatch has landed. That wake is best-effort too: a
      failure is reported to the error ledger, one incident per change, and never raised to the caller.

  Args:
    asset_note: The status folder-note path; its parent is the asset dir.
    item: The git-watch item that woke this tick — either the single-file `changed_files` shape
      (`path`, `status`, `sha`, `author_name`, `author_email`; `path` names `sibling_doc` itself
      on a sibling-item tick, never `asset_note`) or, when `group_members` is given, the grouped
      shape (`dir`, `paths`, `sha`, `author_name`, `author_email`) naming the asset directory and
      the last commit that touched it.
    sibling_doc: The sibling doc's own path, when this tick's item is one of the asset's typed
      documents rather than the status folder-note itself. None for the ordinary status-note tick;
      mutually exclusive with `group_members`.
    group_members: The group's OTHER member paths — every sibling doc a grouped `{dir, paths,
      ...}` item names, excluding the status folder-note itself. Given only for a grouped tick;
      trigger resolution then runs `_resolve_group_trigger` (one pass over every member) instead
      of the single-file `resolve_wake_trigger` / `sibling_doc` branching,
      and `item`'s own `sha`/`author_email` name the group directory's own last commit rather
      than one file's. None for every other call shape; mutually exclusive with `sibling_doc`.
    level_doc: The level document's own path, when this tick's item is one of the level ladder's
      basenames (`LevelDoc.BASENAMES`) rather than the level note itself. Given only when
      `asset_note` is a level note; a level tick naming the note itself passes None, and trigger
      resolution then reads the ordinary ladder off the note alone.
    asset_approved: The owner-relative path token of an asset whose start document just reached
      `approved` (or was re-approved, or whose asset was cancelled), when this call is the one-hop
      upward dispatch that crossing raises on the level note of the product owning releases.
      Trigger resolution short-circuits to `CoordinatorTrigger.ASSET_APPROVED` (honoring the halt
      override); `item` is `{}` on this path. None for every ordinary tick.
    release_start: True when this call is the one-hop downward dispatch raised on a release's own
      status note after `Start release`, and again when the product's `architecture.md` turns approved
      while a release is open. Accepted only by a status note of type `release` — any other note
      refuses it; trigger resolution short-circuits to `CoordinatorTrigger.RELEASE_START` (honoring
      the halt override); `item` is `{}` on this path.
    release_closed: True when this call is the one-hop upward dispatch raised on the level note of the
      product owning releases after a release was closed. Accepted only by a level note — any other note
      refuses it; trigger resolution short-circuits to `CoordinatorTrigger.RELEASE_CLOSED` (honoring the
      halt override); `item` is `{}` on this path.
    release_member: True when this call is the wake a release raises on one asset it carries, after its scaffold
      or closing commit painted the asset. Accepted only by the status note of an asset that is neither a release
      nor a level note — any other note refuses it; trigger resolution short-circuits to the `release-member`
      trigger (honoring the halt override), and a member busy with a job keeps the wake as a declined one; `item`
      is `{}` on this path.
    swept_wake: True when this call is the postman sweep's direct wake after a launch-checkbox job finished, or
      after a retired coordinator job left a ticked launch row standing, or the wake of an operator's edit whose
      asset has moved, with no commit behind it. The trigger is resolved from the note's current state and its
      raised `job-done`, `tick-pending` or `edit-moved` flag alone, the way a
      remembered wake is redeemed; with no flag raised the call does nothing. `item` is `{}` on this path.
    state_recheck: True when this call asks the coordinator to judge the asset's state afresh. Accepted only by an
      asset's status note, a release's included — any other note refuses it; trigger resolution short-circuits to the
      `state-recheck` trigger (honoring the halt override), and a note busy with a job keeps nothing, since the
      running job judges the state itself; `item` is `{}` on this path.
    cascade_target: The `spec_targets` token of a target whose document just turned accepted, when this call is the
      synthetic wake raised on a change's status note so the change carries its cascade on. Accepted only by the
      status note of a change — any other note refuses it; trigger resolution short-circuits to
      `CoordinatorTrigger.CASCADE_TARGET_APPROVED` (honoring the halt override), and a change busy with a job keeps
      the wake as a declined one; the token rides in `payload["target"]` and `item` is `{}` on this path. None for
      every ordinary tick.
    asset_materialized: True when this call is the wake raised on an asset materialized from an expert's proposal,
      after the commit that created it, or that linked it to the document its proposal stood in, landed. Accepted
      only by the status note of an asset that is neither a release nor a level note — any other note refuses it;
      trigger resolution short-circuits to `CoordinatorTrigger.ASSET_MATERIALIZED` (honoring the halt override), and
      an asset busy with a job keeps the wake as a declined one; `item` is `{}` on this path.

  Returns:
    `{"action": "refused", "reason"}` when `release_start` names a note that is not a release, or
    `release_closed` names a note that is not a level note, or `release_member` names a release or a level
    note, or `state_recheck` names a note that is not an asset's status note, or `cascade_target` names a note
    that is not a change, or `asset_materialized` names a release or a level note;
    `{"action": "noop"}`; `{"action": "dispatch-stale", "trigger", "job_id"}` when the dispatch
    matched an already-finished bundle — the trigger is retired, not retried, since the
    git-watch routine's own cursor has already advanced past this item regardless (N2); or
    `{"action": "dispatched", "trigger", "expert", "job_id", "warnings"}` on a fresh dispatch.

  Raises:
    RuntimeError: When the `lazycortex-core` CLI can't be resolved, exits non-zero, or answers naming no job.
    subprocess.CalledProcessError: When a commit of the note fails — the stage-lag note of a finished job,
      the gate-crossing stamp or the rewritten note. The note is put back when that
      succeeds; otherwise the note keeps the uncommitted text and this commit error still propagates. A failed
      stage-lag note leaves the finished job tracked. When it is the rewritten note's
      commit, a job this call queued is also cancelled on a best-effort basis: a failed cancel is named on stderr
      and reported to the error ledger, and the job then stays queued for the retry to join or retire.
    OSError: When the note cannot be read, or the busy guard's sidecar write for a still-running job (its
      dispatch cursor or declined-wake flag) fails; nothing is written. When the note cannot be written or its
      commit cannot be run, for the stage-lag note, the gate-crossing stamp or the
      rewritten note; the note is put back when that succeeds and otherwise keeps the uncommitted text, and a
      finished job whose stage-lag note failed stays tracked. On the rewritten note, whose job
      was already queued, the cancel is attempted as for a failed commit and the error is re-raised. After a
      commit that landed: when the busy guard's clearing of the job marker, the sidecar or note read that decides
      its `tick-pending` wake flag, or the stage-lag
      step's own sidecar writes after its commit, fails, the committed stage-lag note
      stands and the job stays tracked; when the
      note cannot be re-read once the job is let go, the marker is already cleared. The runtime record that follows
      the rewritten note's commit fails with the note committed and the hops already run: when the marker
      update for the tracked job and the consumed wake fails, the job is not tracked, the wake is not consumed,
      the cursor is not moved, no stage-lag wake is recorded and the cancel-failure incident, if one is open for
      that job, stays open; when the dispatch cursor write fails, the job
      is tracked and the wake consumed but the cursor is not moved and no stage-lag wake is recorded; when the
      stage-lag record write fails, the job is tracked, the wake consumed and the cursor moved but the lag of
      the document the dispatch fired over is not recorded as woken. For a stale trigger no job is tracked, and
      the retirement of its bundle raises nothing.
    ValueError: When the settings file exists but cannot be read, is not valid JSON, not UTF-8 text or not a JSON
      object, or when the merged settings cannot be read or no core CLI resolves (a `spec_paths.SettingsError`
      naming the file) while the release hops' targets are resolved: no gate crossing is recorded and no job is
      queued, though a commit that retired a finished coordinator job earlier in the call may stand.
    VaultRootError: When the spec content root cannot be resolved, because `spec.vault_root` is refused or the
      settings file cannot be read as a JSON object (a `BaseException`, not an `Exception`). While the release hops'
      targets are resolved, no gate crossing is recorded and no job is queued, though a commit that retired a
      finished coordinator job earlier in the call may stand; elsewhere in the call it propagates as is.
  """
  # the asset folder and its repo root anchor every path resolved below
  asset_dir = asset_note.parent
  repo_root = flip_gate.repo_root(asset_dir)

  # a cancel an earlier tick could not make stops being an open matter once its job has ended or is gone
  close_settled_cancel_incidents(repo_root)

  # a manual wake (lazy-spec.drive's path-only item) carries neither `sha` nor `author_email` —
  # derive both from the newest commit touching the path, so the operator-author check, the
  # cursor-bounded lookback, and the dispatch-cursor stamp all work exactly as they do for a
  # daemon git-watch item; a daemon item's own fields always win over the derivation
  if item.get(_ITEM_PATH) and (not item.get(_ITEM_SHA) or not item.get(_ITEM_AUTHOR_EMAIL)):
    head = subprocess.run(
        ["git", "log", "-1", "--format=%H%x00%ae", "--", str(item[_ITEM_PATH])],
        cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
        errors = _DECODE_ERRORS,
    )
    if head.returncode == 0 and head.stdout.strip():
      sha, _, email = head.stdout.strip().partition("\x00")
      item = { **item, _ITEM_SHA: item.get(_ITEM_SHA) or sha,
               _ITEM_AUTHOR_EMAIL: item.get(_ITEM_AUTHOR_EMAIL) or email }

  # snapshot the note once — every branch below decides off this one read
  text = spec_paths.read_text(asset_note)
  original_text = text
  frontmatter, fm_end = flip_gate.parse_frontmatter(text)
  body = text[fm_end:]
  markers = spec_job_markers.read(repo_root, asset_note)
  raised_lags = spec_job_markers.read_stage_lag(repo_root, asset_note)
  cursor = _read_dispatch_cursor(repo_root, asset_note)

  # the note's own role picks the ladder and the persona; everything else below is shared
  role = str(frontmatter.get(SpecKey.ROLE) or "")
  is_level = role in LEVEL_ROLES
  asset_type = "" if is_level else str(frontmatter.get(AssetTypeKey.TYPE) or "")
  expert = _CATALOG_EXPERT if is_level else _COORDINATOR_EXPERT
  doc_basenames = LevelDoc.BASENAMES if is_level else None

  # guard: a release-start wake belongs to a release's own status note and to nothing else
  if release_start and asset_type != ReleaseKey.ASSET_TYPE:
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"release-start on a note that is not a release: {asset_note.name}",
    }

  # guard: a release-closed wake belongs to the level note of the product that owns releases and to nothing else
  if release_closed and not is_level:
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"release-closed on a note that is not a level note: {asset_note.name}",
    }

  # guard: a state recheck judges an asset's state, which only an asset's status note carries
  if state_recheck and role != _SPEC_ROLE_STATUS:
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"state-recheck on a note that is not an asset's status note: {asset_note.name}",
    }

  # guard: a release-member wake belongs to the status note of an asset a release carries and to nothing else
  if release_member and (is_level or asset_type == ReleaseKey.ASSET_TYPE):
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"release-member on a note that is not an asset a release carries: {asset_note.name}",
    }

  # guard: a materialized-asset wake belongs to the status note of an ordinary asset and to nothing else
  if asset_materialized and (is_level or asset_type == ReleaseKey.ASSET_TYPE):
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"asset-materialized on a note that is not an ordinary asset: {asset_note.name}",
    }

  # guard: a cascade wake belongs to the status note of a change and to nothing else
  if cascade_target is not None and (is_level or not _is_change_asset(repo_root, asset_dir, asset_type)):
    return {
        TickAction.ACTION: TickAction.REFUSED,
        TickAction.REASON: f"cascade-target-approved on a note that is not a change: {asset_note.name}",
    }

  # Domain(spec.lifecycle):
  # # One coordinator job per asset
  # At most one coordinator action ever runs against a given asset at a time. A reason to act
  # that arrives while one is already running is not queued or replayed — it is remembered as a
  # single flag, since acting on it immediately could mean rewriting the asset's own record out
  # from under the action already in flight. Once free, that flag makes the coordinator look at
  # the asset's current state fresh rather than replay the original reason, since real time has
  # passed and something more specific may already have happened. A flag raised because a launched
  # step just finished survives a wake that gets preempted by something more urgent, so its result
  # is still revisited later; a flag raised for any other reason, including the one a finished
  # coordinator action raises for a launch order it left standing, is cleared the moment any wake
  # at all is acted on for the asset, because whatever runs next already accounts for it. Pausing
  # the asset holds every such flag untouched until the pause is lifted, rather than resolving it
  # into a generic catch-up the operator never asked for.
  # An action that is still waiting its turn has not looked at anything yet: it reads the asset
  # only when it actually starts, so a reason arriving before that is already covered by it and
  # is neither flagged nor replayed — flagging it would make the coordinator act twice on the
  # same change, once in the queued action and once more on the record that action leaves. The
  # same holds for a running action and every change that was already part of what it read
  # when it started: only a change that arrived after that moment is genuinely unseen.
  # An edit to a document that is under active review is never remembered as such a flag, since
  # it is the review's own business, so a busy coordinator does not catch up on it afterwards.
  # The exception is a catalog or product level: a level document that has entered review while
  # the level note still offers to write it is remembered whoever made the change, so the stale
  # offer to write it comes down once the running action finishes.

  # Contract:
  # At most one coordinator job runs against a given note at a time; a wake that arrives while
  # a job is still active for that note never dispatches a second job until the running one
  # finishes.

  # Contract:
  # A state recheck answers `dispatched` only when a coordinator job for the note is queued and
  # unfinished after the call, whether the call queued it or joined one already queued; every
  # other answer leaves no recheck pending (`noop` for a halted or busy note, `refused` for any
  # note that is not an asset's status note, `dispatch-stale` for a dedup hit on a finished job).

  # Contract:
  # A state recheck that finds the note's coordinator job queued or running remembers nothing to
  # redeem afterwards: no wake flag is kept, so the finished job is never followed by a second job
  # for the same recheck.

  # one active coordinator job per asset — unconditional, no halt/command exception
  coordinator_job = markers[JobMarker.COORDINATOR_JOB]
  if isinstance(coordinator_job, dict):
    # a tracked job is settled, running or finished, so a cancel of it that an earlier tick could
    # not make is no longer an open matter; with nothing remembered this spawns nothing
    error_report.resolve_marked(
        repo_root, _cancel_incident(coordinator_job[JobMarker.EXPERT], coordinator_job[JobMarker.JOB_ID]),
    )
    marker = gate_tick.find_active_job_marker(
        repo_root, coordinator_job[JobMarker.EXPERT], coordinator_job[JobMarker.JOB_ID],
    )

    # a bundle with no terminal marker yet is still running
    if marker is None:
      # a job still in the queue reads the tree only when the pump claims it, so this item —
      # and every commit before the claim — is already covered by the queued job itself. The
      # dispatch cursor moves past the item so the job's own later commit cannot replay it as a
      # bot-buried operator edit, and no `declined` flag is stamped, since there is nothing left
      # to redeem once the job runs. A `job-done` flag already raised is left as it is.
      # queued, never claimed — covered, nothing to defer
      if gate_tick.is_job_queued(
          repo_root, coordinator_job[JobMarker.EXPERT], coordinator_job[JobMarker.JOB_ID],
      ):
        _stamp_dispatch_cursor(repo_root, asset_note, item.get(_ITEM_SHA))
        return { TickAction.ACTION: TickAction.NOOP }

      # a recheck asked while a job runs is that job's own reading — the running job rewrites the state
      # itself, so nothing is kept to redeem
      if state_recheck:
        return { TickAction.ACTION: TickAction.NOOP }

      # the claim head is the commit a claimed job's inputs were checked against; the job read them at or
      # after it, so an item already reachable from that commit was inside what it read, covered the same way —
      # only a change that reached the tree after the claim is genuinely unseen and deferred.
      # A bundle without the marker (an older pump, a synthetic wake with no commit) reads as
      # unseen, the conservative side. The daemon checkout only ever fast-forwards, so no member
      # commit of a group is reachable only through a merge the claim missed.
      # limit: a grouped item is judged by its newest commit alone, check every member if merges appear
      claim_head = gate_tick.read_job_claim_head(
          repo_root, coordinator_job[JobMarker.EXPERT], coordinator_job[JobMarker.JOB_ID],
      )
      item_sha = item.get(_ITEM_SHA)
      # the running job already read this commit — covered, nothing to defer
      if claim_head and item_sha and _is_ancestor(repo_root, item_sha, claim_head):
        _stamp_dispatch_cursor(repo_root, asset_note, item_sha)
        return { TickAction.ACTION: TickAction.NOOP }

      # the git-watch cursor advances past this item regardless of the noop below, so a
      # wake-worthy tick seen here would otherwise be lost the moment the job finishes with
      # nothing further changing the note (N2) — one sidecar flag, no note write, no commit;
      # job-done already means "wake me", so a later decline must never overwrite it
      wake_members = group_members if group_members is not None else [
          doc for doc in ( sibling_doc, level_doc ) if doc is not None
      ]

      # the operator-edit signal under the same review-active rule the trigger ladder applies: on a grouped tick
      # only the item's own commit touching the note or a member not under active review counts, on a document's
      # own tick the document must not be under active review, and a note's own tick judges the author alone
      if group_members is not None:
        operator_signal = _query_item_operator_signal(
            repo_root, item, _find_all_signal_paths(repo_root, item, asset_note, group_members),
        )
      else:
        doc = sibling_doc or level_doc
        operator_signal = _BOT_MARK not in item.get(_ITEM_AUTHOR_EMAIL, "") and (
            doc is None or _is_member_signal_eligible(doc)
        )

      # an operator who changed only the text of the asset's documents leaves nothing to redeem once the job
      # finishes, under the same judgement the trigger ladder applies (operator decision 2026-12-09); a level note's
      # documents and a note's own tick are outside that rule
      if operator_signal and level_doc is None and ( group_members is not None or sibling_doc is not None ):
        operator_signal = not _is_text_only_window(repo_root, asset_note, cursor)

      # a level document that entered review while the note still hangs its `Write` row is the DOC_LANDED wake
      # `_resolve_level_trigger` fires for any author, so the stale row is redeemed once the running job finishes
      doc_landed = level_doc is not None and level_doc.name in review_rows.find_all_hanging_write_docs(body) \
          and not _is_member_signal_eligible(level_doc)

      # a release-member or materialized-asset wake carries no item to judge, and the change it reports is real, so
      # a busy asset always keeps it as a declined wake to redeem once the running job finishes
      if (
          markers.get(JobMarker.PENDING_WAKE) is None
          and (release_member or asset_materialized or cascade_target is not None or doc_landed or _has_group_wake(
              frontmatter, body, wake_members, raised_lags = raised_lags,
              operator_signal = operator_signal, basenames = doc_basenames,
          ))
      ):
        spec_job_markers.update(repo_root, asset_note, { JobMarker.PENDING_WAKE: JobMarker.DECLINED })
      # limit: an approval crossing waits for the job too, evaluate it before this branch if the wait costs
      return { TickAction.ACTION: TickAction.NOOP }

    # Contract:
    # A finished coordinator job's tracking marker is cleared only after the stage-lag note its ending owes is
    # committed. When that commit fails the call raises and the job stays tracked, so the next tick finds it again.
    # The note is back to the text it had; when putting it back fails too, the commit's own error still propagates
    # and the note keeps the uncommitted text.

    # Domain(spec.lifecycle):
    # # A finished coordinator job is let go only after its ending is recorded
    # When a new reason to act meets a coordinator job that has already ended, the job is let go only
    # after everything its ending owes the asset is recorded. For a job that completed, that is the stage-lag
    # step; a job that died owes the asset nothing, since its death is reported as a failure of the tooling. If
    # recording fails, the job stays tracked, so the next pass meets the same finished job and tries again. The
    # failed record is taken back by putting the note back as it was, but putting it back can fail too: then the
    # note keeps the unrecorded text, the failure is reported, and the next pass reads that text as the note's
    # own.
    # A launch row the asset still holds ticked when the job is let go is an order that job left undone: it
    # wakes the coordinator once more, at once, even when the new reason alone would wake nobody. It takes the
    # place of a wake turned away while the job ran. No such wake is owed while the wake of a finished launch step
    # already waits, while a launch job is still running, on a halted or cancelled asset, or when the job was
    # itself such a wake.

    # the bundle finished since the last tick — retire it now so a trigger firing this
    # same tick dispatches immediately instead of first colliding with the old dedup key (M1)
    # a dead bundle holds no dedup key, and it stays for diagnostics
    if marker != gate_tick.JOB_MARKER_DEAD:
      gate_dispatch.consume_stale_job(
          repo_root, coordinator_job[JobMarker.EXPERT], coordinator_job[JobMarker.JOB_ID])

    # a finished job ends the matter of the dead ones before it; one that left an approved document at `draft` wakes
    # the coordinator once, and the second time the lag is reported — the same steps the gate tick takes when it
    # sweeps the job first; the lag check commits the note itself
    lagged = False
    if marker == gate_tick.JOB_MARKER_DONE:
      gate_dispatch.retire_dead_jobs(
          repo_root, coordinator_job[JobMarker.EXPERT],
          gate_dispatch.coordinator_dedup_key(_to_rel_path(repo_root, asset_note)),
      )
      lagged = bool(gate_tick.update_stage_lag(asset_note, asset_dir, repo_root,
                                               job_id = coordinator_job[JobMarker.JOB_ID]))

    # the marker is cleared last, once the commit of the job's retirement is in: a commit that
    # failed above raised with the job still tracked. A ticked launch row the job left standing raises
    # its wake in the same write, for the redemption below to carry out
    retire: dict[str, str | None] = { JobMarker.COORDINATOR_JOB: None }
    if gate_tick.is_tick_pending(asset_note, repo_root, coordinator_job[JobMarker.TRIGGER]):
      retire[JobMarker.PENDING_WAKE] = JobMarker.TICK_PENDING
    markers = spec_job_markers.update(repo_root, asset_note, retire)

    # the stage-lag step may have committed the note itself, so every branch below decides off the state it left
    if lagged:
      text = spec_paths.read_text(asset_note)
      original_text = text
      frontmatter, fm_end = flip_gate.parse_frontmatter(text)
      body = text[fm_end:]
      markers = spec_job_markers.read(repo_root, asset_note)
      raised_lags = spec_job_markers.read_stage_lag(repo_root, asset_note)

  # an old install's note still carrying either retired frontmatter pending-note key reads as a
  # declined-wake for this tick — redeemed the same way the sidecar flag is below, and stripped
  # off the note on whichever write follows (`_strip_legacy_pending`, applied to `fm_text` once
  # it's built further down)
  legacy_pending = _LEGACY_PENDING_EDIT_KEY in frontmatter or _LEGACY_PENDING_DOC_KEY in frontmatter

  # resolve what woke the coordinator, honoring the halt override
  doc_transition = None
  group_transitions: dict[str, str] = {}
  if group_members is not None:
    trigger, group_transitions = _resolve_group_trigger(
        repo_root, frontmatter, body, item, markers, group_members, asset_note, cursor,
        raised_lags = raised_lags,
    )

    # the FULL set stamps into spec_coordinator_doc_state below; `doc_transition` only carries
    # the first-sorted pair so every other consumer built around a single (basename, value) —
    # the History line, the dedup match — keeps working unchanged
    if trigger == CoordinatorTrigger.DOC_TRANSITION:
      first = sorted(group_transitions)[0]
      doc_transition = (first, group_transitions[first])
  elif asset_approved is not None:
    # halt silences the upward approval wake exactly like every other automation trigger
    # (playbook § 1); `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.ASSET_APPROVED
  elif release_start:
    # halt silences the downward release-start wake the same way; `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.RELEASE_START
  elif release_closed:
    # halt silences the upward release-closed wake the same way; `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.RELEASE_CLOSED
  elif release_member:
    # halt silences the release's member wake the same way; `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.RELEASE_MEMBER
  elif asset_materialized:
    # halt silences the materialized-asset wake the same way; `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.ASSET_MATERIALIZED
  elif state_recheck:
    # halt silences the recheck the same way; `item` is empty on this synthetic path
    trigger = None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.STATE_RECHECK
  elif cascade_target is not None:
    # halt silences the cascade wake the same way; `item` is empty on this synthetic path
    trigger = (
        None if flip_gate.is_true(frontmatter, SpecHaltKey.HALTED) else CoordinatorTrigger.CASCADE_TARGET_APPROVED
    )
  elif swept_wake:
    # the postman's direct wake carries no git item, so nothing here may read as an operator edit: the
    # raised flag alone decides, through the same redemption a remembered wake takes below
    trigger = None
  elif is_level:
    # the level ladder reads its own documents rather than an asset's siblings, and resolves the
    # full transition set in one pass exactly as the grouped asset form does
    trigger, group_transitions = _resolve_level_trigger(
        repo_root, frontmatter, body, item, [ level_doc ] if level_doc is not None else [], cursor,
        raised_lags = raised_lags,
    )
    if trigger == CoordinatorTrigger.DOC_TRANSITION:
      first = sorted(group_transitions)[0]
      doc_transition = (first, group_transitions[first])
  elif sibling_doc is not None:
    resolved = _resolve_doc_transition(sibling_doc, frontmatter, raised_lags = raised_lags)

    # halt silences a doc-transition wake exactly like every other automation trigger
    # (playbook § 1) — a sibling item never carries the COMMAND exemption, since COMMAND is
    # read off the asset note's own body, not the sibling
    if resolved is None or flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
      trigger = None
    else:
      trigger = CoordinatorTrigger.DOC_TRANSITION
      doc_transition = resolved
  else:
    trigger = resolve_wake_trigger(repo_root, frontmatter, body, item, markers, cursor)

  # nothing else claimed this tick — a raised `job-done`, `declined`, `tick-pending` or `edit-moved` wake (or a
  # legacy install's pending-note key) redeems by re-resolving triggers against the asset's CURRENT
  # on-disk state, since the flag alone doesn't say what specifically changed meanwhile;
  # unlike the shape-specific branches above, this always scans every sibling doc in the asset
  # directory rather than only the member(s) this tick's own item happened to name
  # snapshotted once, up front, and never reset below — the ORIGINAL flag value must survive
  # even when a normal-ladder trigger (COMMAND/ANSWER/DOC_TRANSITION/OPERATOR_EDIT)
  # resolves before this block ever runs, so the consumption check further down can still tell a
  # `declined`, `tick-pending` or `edit-moved` wake was riding along on whichever trigger actually won
  redeemed_wake = markers.get(JobMarker.PENDING_WAKE)
  if trigger is None and (redeemed_wake in _REDEEMED_WAKES or legacy_pending):
    redeem_members = sorted(
        entry for entry in doc_paths.list_documents(asset_dir)
        if spec_doc_types.is_ladder_document(entry, doc_basenames)
    )
    if is_level:
      trigger, group_transitions = _resolve_level_trigger(
          repo_root, frontmatter, body, item, redeem_members, cursor, raised_lags = raised_lags,
      )
    else:
      trigger, group_transitions = _resolve_group_trigger(
          repo_root, frontmatter, body, item, markers, redeem_members, asset_note, cursor,
          raised_lags = raised_lags,
      )
    if trigger is None:
      # nothing specific replayed — the generic fallback token per the flag that forced this
      # redemption; a legacy-only note (no sidecar flag) falls back the same way declined does.
      # A halted asset is a noop here, never a fallback dispatch: `_resolve_group_trigger` already
      # returned None for exactly that reason (its halt override, COMMAND excepted — but COMMAND
      # would have set `trigger` above, never reaching this branch), and forcing a fallback trigger
      # anyway would both dispatch AND consume the flag below, permanently losing the wake instead
      # of leaving it for the operator to lift the halt and redeem later.

      # Decision: the text-only judgement gates the busy branch that raises `declined`, not this fallback — a
      # `declined` flag is also raised by a release-member wake or a landed level document, whose wake is real
      # and would be lost here whenever the same span also holds a text-only operator edit

      # the generic token per the redeemed flag, a halted asset excepted
      if not flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
        trigger = (
            CoordinatorTrigger.JOB_DONE if redeemed_wake == JobMarker.JOB_DONE
            else CoordinatorTrigger.TICK_PENDING if redeemed_wake == JobMarker.TICK_PENDING
            else CoordinatorTrigger.OPERATOR_EDIT
        )
    elif trigger == CoordinatorTrigger.DOC_TRANSITION:
      first = sorted(group_transitions)[0]
      doc_transition = (first, group_transitions[first])

  # the gate crossing this tick observed, read BEFORE the no-trigger exit below: the edge does not
  # belong to this asset's own wake — an approval reaches the release owner's level ladder above —
  # and both its gates are normally flipped by a bot-authored commit that wakes nothing here, so a
  # crossing evaluated after the exit would be lost (N1)
  cur_ready = None
  owner_edge_crossed = False
  cancel_crossed = False
  member_cancel_crossed = False
  cascade_crossed = False
  delta_crossed = False
  prev_ready: dict = {}
  if not is_level:
    prev_ready = _read_marker_dict(frontmatter, SpecCoordinatorReadyStateKey.STATE)
    cur_ready = {
        Gate.DESIGN_DONE: flip_gate.is_true(frontmatter, Gate.DESIGN_DONE),
        Gate.SPEC_CANCELLED: flip_gate.is_true(frontmatter, Gate.SPEC_CANCELLED),
    }

    # a change also tracks its cascade, the one more thing its place in the release's delta waits for
    if _is_change_asset(repo_root, asset_dir, asset_type):
      cur_ready[SpecCascadeKey.DONE] = flip_gate.is_true(frontmatter, SpecCascadeKey.DONE)

    # Domain(spec.lifecycle):
    # # A cancellation is a change everyone concerned has to see
    # Cancelling an asset, or lifting the cancellation, changes what the product's next release carries, so the
    # product that owns releases is told, exactly as it is told when a design is approved. A release is told the
    # same way when it is cancelled itself: a cancelled release is finished and no longer stands in the way of a
    # new one. The approval of a release's own design is never such a change, since a release is created with
    # that gate already closed. A cancellation also changes the cancelled note's own state, so the note's own
    # coordinator is woken to put it in order, whoever made the change, when nothing else has woken it —
    # unless the note is halted, which silences every wake but an explicit command. Cancelling an asset, or
    # lifting its cancellation, also tells the open release that carries it, since what that release builds has
    # changed.
    # The approval of a design is noticed the same way, in both directions. A snapshot recorded before the approval
    # gates were tracked reads as matching, so the upgrade itself raises no wake.
    # An approved asset waits in the open release's list of candidates even when the release does not carry it
    # yet, so its cancellation, or a lifted cancellation, tells that release too: the release decides whether it
    # owes a rebuild. A change with an approved design enters that list only once it has been carried into its
    # targets, so the moment that completes, or is undone, tells the open release as well, member or not, and
    # tells nobody else. A snapshot recorded before a change's cascade was tracked reads as matching on it.

    # every tracked key rides the same marker, in both directions; a recorded marker from before a key was tracked
    # reads as matching on it, so the upgrade itself raises no hop
    crossed = {
        key for key, value in cur_ready.items()
        if value != prev_ready.get(key, value if prev_ready else False)
    }
    cascade_crossed = SpecCascadeKey.DONE in crossed
    crossed.discard(SpecCascadeKey.DONE)

    # a release is created with its design gate closed, so only its cancellation is a crossing
    if asset_type == ReleaseKey.ASSET_TYPE:
      crossed.discard(Gate.DESIGN_DONE)
    owner_edge_crossed = bool(crossed)
    cancel_crossed = Gate.SPEC_CANCELLED in crossed
    member_cancel_crossed = cancel_crossed and asset_type != ReleaseKey.ASSET_TYPE

    # a crossing that moves the asset into or out of the open release's delta reaches that release, member or not:
    # a cascade completed or undone on an approved change, or the cancellation of an asset whose design was approved
    delta_crossed = (
        (cascade_crossed and cur_ready[Gate.DESIGN_DONE])
        or (member_cancel_crossed and (cur_ready[Gate.DESIGN_DONE] or bool(prev_ready.get(Gate.DESIGN_DONE))))
    )

  # Domain(spec.lifecycle):
  # # Whom a change must tell is known before the change is recorded
  # A change of an asset's design approval tells only the product that owns releases. A cancellation, or a lifted
  # cancellation, tells that product too and, for an asset that is not itself a release, also the open release
  # that carries the asset, and only when that release does carry it or the asset's design was approved. A
  # release's own design gate tells nobody:
  # only its cancellation tells the owning product. An accepted verdict on one of the asset's documents, with no
  # gate moving, tells only the open release that carries the asset, when one does. The product that owns releases
  # is told only when that document is the asset's starting document approved again, on an asset that is not itself
  # a release, and only if a gate crossing in the same pass has not already told it. Whenever a document of the
  # asset is approved, every change still waiting for that asset as one of its targets is told as well; that telling
  # is separate from the releases and the product above.
  # A change that moves an approved asset into or out of the open release's candidates tells that release even when
  # it does not carry the asset: a cancellation or a lifted cancellation of an asset whose design was approved, and
  # a change's cascade completed or undone while its design stands approved. The release is told once per pass.
  # Whom a change has to tell is worked out before the change is recorded or any work is queued. If that cannot be
  # worked out, the change is not recorded at all, so the next pass sees the same change again and nobody is
  # skipped (what the pass already did to let a finished coordinator job go may stand); recording it first and
  # failing to find the parties afterwards would lose the change for good. Only the telling itself is best-effort,
  # and it runs after the record has landed.

  # Contract:
  # Everything the release hops need, the asset's product key and its release owner's level note, is resolved
  # before the tick records a gate crossing, stamps the note or queues a job. When that lookup raises, the call
  # raises with the gate crossing unrecorded (no ready-state or doc-state stamp, no commit of it) and the tick's
  # job unqueued, so a retry observes the same crossing. What the call already did to retire a finished
  # coordinator job (the commit of its stage-lag note, its cleared tracking marker, its
  # retired bundle, a wake flag or stage-lag record the stage-lag step wrote, the `tick-pending` wake flag raised as
  # the job was let go) may stand.

  # whom a crossing has to tell is worked out here, before the crossing is recorded or anything is queued: a
  # lookup that raises leaves the tick with nothing written, so the retry observes the same crossing again,
  # whereas one raising after the record would lose the crossing for good
  hop_key: str | None = None
  owner_note: Path | None = None
  hops_resolved = owner_edge_crossed or member_cancel_crossed or delta_crossed
  if hops_resolved:
    hop_key, owner_note = _resolve_release_hops(repo_root, asset_dir)

  # a cancellation crossing nothing else woke on still wakes the note's own coordinator, halt excepted
  if trigger is None and cancel_crossed and not flip_gate.is_true(frontmatter, SpecHaltKey.HALTED):
    trigger = CoordinatorTrigger.OPERATOR_EDIT

  # no trigger this tick: record a gate crossing if one landed, wake the release owner that
  # crossing reaches, and leave without dispatching
  if trigger is None:
    # a crossing that landed on a commit nothing else woke on still has to be recorded and
    # dispatched onward: the approval edge is flipped by bot-authored commits (the coordinator's own
    # `flip-gate` write), which suppress this asset's own wake but say nothing about the
    # release owner above. The whole observed snapshot is stamped, exactly as the
    # dispatching path stamps it, so the edge cannot re-fire on a later tick.
    # A marker lacking the approval keys is stamped to the full snapshot on its first wake, so a
    # later approval or reopening is measured against a recorded value rather than read as matching.
    stamped = owner_edge_crossed or cascade_crossed or _is_marker_legacy(prev_ready, cur_ready or {})
    fm_head = text[:fm_end]
    if stamped and cur_ready is not None:
      fm_head = gate_tick.set_fm_json(fm_head, SpecCoordinatorReadyStateKey.STATE, cur_ready)
    text = fm_head + text[fm_end:]

    # only a stamp reaches the note here: a finished job's own line was committed by the guard
    # above, and a job merely consumed left no note text behind, so that tick writes nothing at all
    if stamped:
      # name what actually landed: a crossing outranks an upgrade
      what = (
          f"recorded gate crossing on {asset_dir.name}" if owner_edge_crossed or cascade_crossed
          else f"recorded gate snapshot on {asset_dir.name}"
      )
      # a commit that fails puts the note back, so the retry observes the same crossing and no
      # stamp outlives the record it stands for
      gate_tick.write_and_commit_note(
          asset_dir, asset_note, note_explainers.heal_note_text(asset_note, text),
          original_text = original_text, subject = f"{_DISPATCH_AUTHOR_NAME}: {what}", commit = _commit,
      )

    # the hop runs after the record lands, so a failing release owner can't lose the stamp
    if owner_edge_crossed:
      _wake_resolved_owner(repo_root, owner_note, asset_dir)

    # a member's cancellation, or a crossing that moves the asset into or out of the delta, changes what the open
    # release builds, so that release is told too
    if member_cancel_crossed or delta_crossed:
      _wake_open_release(repo_root, asset_note, key = hop_key, members_only = not delta_crossed)
    return { TickAction.ACTION: TickAction.NOOP }

  # an accepted verdict on one of the asset's documents, read before the dispatch while every stage still stands as
  # the verdict found it; the hops it raises run only once this asset's own dispatch has landed
  accepted_docs: list[Path] = []
  start_reapproved = False
  if trigger == CoordinatorTrigger.DOC_TRANSITION and doc_transition is not None and not is_level:
    accepted_docs, start_reapproved = _read_accepted_verdicts(
        repo_root, asset_dir, asset_type,
        transitions = group_transitions or dict([ doc_transition ]),
        recorded = _read_doc_state(frontmatter),
    )

  # an accepted verdict raises the same hops with no crossing behind it, so their targets are resolved here,
  # still ahead of the queued job and of every stamp
  if accepted_docs and not hops_resolved:
    hop_key, owner_note = _resolve_release_hops(repo_root, asset_dir)

  # assemble and queue the coordinator job's wire bundle — the level branch reads the level
  # ladder's own layers instead of the asset's type and targets
  protocols: list[str] = []
  if is_level:
    source, context, warnings, payload, dedup_key, protocols = _build_level_bundle(
        repo_root, asset_note, role, trigger,
        doc_transition = doc_transition[0] if doc_transition is not None else None,
        asset_approved = asset_approved,
    )
  else:

    # Contract:
    # On the wake of an asset's status note, the context handed to a dispatched coordinator job
    # lists the product and folder-note rule layers outermost first: every ancestor product's level
    # note, then the owning product's note, then the container folder-notes between the product root
    # and the asset folder, shallowest first, so the layer closest to the asset lands last among them.
    # A container without a folder-note MUST contribute no entry and no warning.

    # build the asset wake's bundle from the asset's own type and targets
    source, context, warnings, payload, dedup_key = _build_bundle(
        repo_root, asset_dir, asset_note, text[:fm_end], trigger,
        doc_transition = doc_transition[0] if doc_transition is not None else None,
    )

  # a grouped tick's FULL transition set rides in payload too — `payload["doc"]` above already
  # names the first-sorted basename, "docs" only needs to appear when there is more than one to
  # add, so the coordinator can process every transitioned sibling in one pass
  if len(group_transitions) > 1:
    # waiver: payload wire-key literal, same wire-schema dict as `_build_bundle`'s own wire-key literals
    payload["docs"] = sorted(group_transitions)

  # a cascade wake names the target whose approval the change waited for
  if cascade_target is not None:
    # waiver: payload wire-key literal, same wire-schema dict as `_build_bundle`'s own wire-key literals
    payload["target"] = cascade_target

  # a job-done wake names the launch job that just finished, so the coordinator can read its response
  if trigger == CoordinatorTrigger.JOB_DONE and isinstance(last_job := markers.get(JobMarker.LAST_JOB), dict):
    payload[JobMarker.LAST_JOB] = last_job

  # the wire bundle names the expert, the payload, the source — the note, marked as text — and the dedup key
  bundle = {
      gate_dispatch.WireKey.EXPERT: expert,
      gate_dispatch.WireKey.PAYLOAD: payload,
      gate_dispatch.WireKey.SOURCE: gate_dispatch.build_embedded_entries(source),
      gate_dispatch.WireKey.DEDUP_KEY: dedup_key,
  }

  # context is optional on the wire — only sent when there's actually something in it
  if context:
    bundle[gate_dispatch.WireKey.CONTEXT] = gate_dispatch.build_path_entries(context)

  # Domain(spec.lifecycle):
  # # Playbooks a coordinator job carries
  # Every coordinator job is handed the common coordinator playbook, the common gate rules and the markdown shapes
  # of the operator's channel, whichever path queued it, and beside them the playbook slice that only its cause of
  # waking needs. A wake over a finished job gets the slice on judging that job's result and opening review on it; a
  # wake over a document that changed stage gets the slice on running the coherence check. Every other cause has no
  # slice and takes the common playbook, the common gate rules and the markdown shapes alone. A job woken on a level
  # note also carries its level playbook, beside the same common playbook, gate rules, markdown shapes and slice.
  # The gate rules are split by who reads them. The common ones go to every job. The rules only a release note reads,
  # which say when each release gate closes, are added for a job woken on a release's own status note and for no
  # other asset's note. The level gate rules are added for a job woken on a level note and nowhere else. The
  # refusals of a gate flip are never handed over: the coordinator reads them when a gate flip is refused or fails,
  # and before it repairs a cancel or an un-cancel made by hand. A slice tied to a condition rather than to a cause
  # of waking is never handed over either; the coordinator reads it when the condition the common playbook names
  # holds.
  # The links split by how the coordinator gets them. The common playbook, the common gate rules, the extra gate
  # rules of a release note or a level note, the level playbook on a level note, the slice of the cause of waking
  # and the note the job woke on arrive as text in the first message of the job, so the coordinator never opens
  # those files. The markdown shapes of the operator's channel are handed over by name, and the coordinator opens
  # them before it writes its first block into a note. Context files are handed over by name too, and the
  # coordinator opens one when a decision bears on it.

  # the level playbook (if any), the common playbook, the common gate rules, the extra gate rules of the note the
  # job woke on (release or level), the channel's markdown part and the trigger's slice; core unions them with the
  # dispatching routine's own protocols, which is how one routine serves two ladders with two playbooks. The
  # playbooks, the gate rules and the slice are marked as text of the first message; the channel's markdown part
  # stays named
  bundle[_WIRE_PROTOCOLS] = [
      *gate_dispatch.build_embedded_protocols([ *protocols, CoordinatorPlaybook.COORDINATION_PLAYBOOK,
                                                CoordinatorPlaybook.GATE_RULES,
                                                *_select_role_gate_rules(is_level, asset_type) ]),
      CoordinatorPlaybook.DISPATCHER_CALLOUTS,
      *gate_dispatch.build_embedded_protocols(list(_TRIGGER_SLICES.get(trigger, ()))),
  ]

  # queue the coordinator job through core; its answer names the queued job
  response = gate_dispatch.core_dispatch_job(repo_root, bundle)
  job_id: str = response[gate_dispatch.WireKey.JOB_ID]

  # core tells what it could not do for the job it queued, such as a guideline it could not cut into pieces
  warnings.extend(gate_dispatch.read_answer_warnings(response))

  # whether the answer names a job that was queued before this call, and whether that job has
  # already finished. A dedup hit matching a finished-but-unconsumed bundle is retired rather than
  # tracked — left unconsumed, the same terminal bundle would keep matching this dedup key on
  # every future tick. The git-watch cursor has already moved past this item regardless (N2), so
  # this trigger is retired, not retried — the busy guard above (a finished bundle retired before
  # the dispatch) makes this path rare, reached only by a genuine same-tick race rather than the
  # routine steady state it used to be.
  joined = response.get(gate_dispatch.WireKey.STATUS) == gate_dispatch.ALREADY_QUEUED_STATUS
  stale = joined and gate_tick.find_active_job_marker(repo_root, expert, job_id) is not None

  # these three stamps land on EVERY exit past this point, stale-retire included (I6) — a
  # stale-retired trigger still genuinely fired (the sibling's review_result really did change,
  # or the ticked question really was new); leaving them unset on that exit would let the exact
  # same content re-fire the identical trigger on a later, non-stale tick, since nothing else
  # ever records that this worker already reacted to it. A legacy install's retired pending-note
  # keys are stripped here too — this write is "the nearest write" `_strip_legacy_pending`'s own
  # docstring promises, whatever the trigger that produced it.
  fm_text = _strip_legacy_pending(text[:fm_end])

  # record the approval-gate snapshot this tick observed, regardless of whether it crossed
  # anything, so the NEXT tick's crossing check compares against the latest state (N1) — a
  # level note has no `cur_ready` to stamp, since it never runs the check itself. A
  # marker that already records every observed value is left as it is, so a wake that changed
  # nothing does not rewrite it — unless it is a legacy marker, one whose keys differ from the
  # observed snapshot's (including one still carrying the retired `spec_develop_done` /
  # `spec_tests_passing`, or a change's marker from before its cascade was tracked), which is
  # stamped on its first wake
  if cur_ready is not None and (_has_snapshot_changed(cur_ready, prev_ready)
                                or _is_marker_legacy(prev_ready, cur_ready)):
    fm_text = gate_tick.set_fm_json(fm_text, SpecCoordinatorReadyStateKey.STATE, cur_ready)

  # stamp the answered-question fingerprint so an identical ticked block never re-fires ANSWER
  # once this worker has already reacted to it (I1/I-D)
  answered_block = (
      _find_ticked_question_block(body)
      if trigger == CoordinatorTrigger.ANSWER else None
  )
  if answered_block is not None:
    fm_text = note_ops.set_fm_scalar(
        fm_text, AnsweredQuestionKey.FINGERPRINT, compute_answer_fingerprint(answered_block),
    )

  # stamp the sibling's transitioned review_result so an unchanged re-tick never re-fires
  # DOC_TRANSITION for the same basename+value (mirrors the ANSWER fingerprint stamp above)
  lag_docs: list[Path] = []
  if doc_transition is not None:
    basename, new_value = doc_transition
    state = _read_doc_state(frontmatter)

    # a grouped (or redeemed-declined) tick may have found MORE than one sibling transition in
    # the same pass — stamp them all now so none is lost to a later tick; every
    # other DOC_TRANSITION path (single sibling-doc tick) always has exactly one pair here
    state.update(group_transitions or { basename: new_value })
    fm_text = gate_tick.set_fm_json(fm_text, SpecCoordinatorDocStateKey.STATE, state)

    # a lagging document this wake fired over spends its one wake once the note is committed below
    lag_docs = [ doc_paths.locate(asset_dir, name) for name in group_transitions or { basename: new_value } ]

  # Contract:
  # The status folder-note MUST be written and committed in this final write only when the produced
  # text differs from the note's bytes as the call last read them, at its start or after the commit
  # that retired a finished coordinator job — a frontmatter stamp or a legacy-key strip. The write covers a
  # retired (stale) trigger under the same condition. The stage-lag note of a finished job is committed on its own
  # before that, and the text the retirement left is then the starting
  # bytes. A wake that changes nothing MUST leave the note byte-identical and MUST NOT create a
  # commit. A call that resolves no trigger writes the note only to record a gate-state stamp, and
  # writes nothing when none is owed.

  # Contract:
  # Nothing durable outlives a failed note commit. When the commit of any note write of the call
  # fails, the call raises with the note back to the text it had. When putting the note back fails
  # too, the commit's own error still propagates, with the restore failure attached to it as a note
  # and named on stderr, and the note keeps the uncommitted text, which the retry reads as already
  # recorded. When it is the final write of a dispatching call, the call also leaves no coordinator
  # job tracked, no pending wake consumed, the dispatch cursor not moved, no bundle matched as
  # already finished retired, no stage-lag wake recorded for the document the dispatch fired over,
  # and no hop dispatched. Once the note is back, the retry therefore meets the same trigger and
  # the same crossing.
  # A job this call queued is cancelled on a best-effort basis. When the cancel succeeds, the
  # job's dedup key is free and the retry queues afresh. When it fails, the job stays queued with
  # no marker and the retry joins it, or retires it if it has finished by then, so no second job
  # is queued. A failed cancel is named on stderr and reported to the error ledger with the cause
  # `queued-job-cancel-failed`, while the commit's own error still propagates. That report opens an
  # incident remembered per job. A call closes it for a job it finds tracked, and for a job it joins
  # only once the job is really tracked or retired as stale: when the record that tracks it raises,
  # the incident stays open. Every call also begins by closing the incident of a job that has reached
  # a terminal marker or whose bundle is gone. That sweep never raises: an incident whose job state
  # cannot be read stays open and is named on stderr, and the other incidents are still handled.
  # While the job is still queued or running and untracked, the incident stays open. A job the call
  # merely joined is never cancelled.

  # Domain(spec.lifecycle):
  # # The record of a wake is committed before anything else remembers it
  # The asset's own record of a wake is committed first. Everything else that remembers the wake is written only
  # after that: which coordinator work is under way, the spent reminder to wake, how far the watch has read, a
  # finished piece of work being put away, and a lag having spent its one wake. If the record cannot be committed,
  # nothing is remembered and the note is put back as it was, so the next pass meets the same reason to act and the
  # same change. Putting the note back can fail too: then the note keeps the unrecorded text, the failure is
  # reported, and the next pass reads that text as the note's own. Work this pass queued is called off (work it
  # only joined never is), but the calling off may itself fail: then the queued work stays queued, the next pass
  # joins it (or puts it away if it has finished by then) instead of queueing a second one, and the failure is
  # reported. It is also remembered as an open problem for that piece of work. The pass that takes the work up
  # closes the problem only once the work is really being kept track of; if keeping track of it fails, the problem
  # stays open, and so it does while the work is still waiting or running and nobody has taken it up. Every pass
  # starts by closing the problems of work that has ended or no longer exists. When the state of a piece of work
  # cannot be read, its problem stays open, the failure is reported, and the other problems are still dealt with.
  # Once the record is in, the parties the change concerns are told whatever becomes of the rest.

  # write and commit only when something above actually changed the note — an I6 stamp, a
  # legacy-key strip; a plain wake leaves the note
  # byte-identical and costs no commit at all, so explainer healing rides real writes only
  new_text = fm_text + body
  if new_text != original_text:
    # the note is committed before anything else is recorded about this wake: a commit that fails
    # puts the note back and raises with no job tracked, no wake consumed, no cursor moved and no
    # bundle retired, so the retry meets the same trigger and the same crossing. A job this very
    # call queued is cancelled, which frees its dedup key for the retry; a job the call only
    # joined was queued by someone else and is left alone
    try:
      gate_tick.write_and_commit_note(
          asset_dir, asset_note, note_explainers.heal_note_text(asset_note, new_text),
          original_text = original_text,
          subject = (
              f"{_DISPATCH_AUTHOR_NAME}: stale dispatch for {trigger} on {asset_dir.name}" if stale
              else f"{_DISPATCH_AUTHOR_NAME}: wake {trigger} on {asset_dir.name} → {expert} ({job_id})"
          ),
          commit = _commit,
      )
    except (OSError, subprocess.CalledProcessError):
      # the cancel is best-effort: a job that could not be cancelled stays queued, the retry joins
      # it or retires it once it finished, and the failure is named and reported, never dropped
      if not joined and not gate_dispatch.cancel_job(repo_root, expert, job_id):
        detail = f"could not cancel job {expert}/{job_id} after a failed note commit on {asset_dir.name}"
        sys.stderr.write(f"coordinator-dispatch: {detail}\n")
        error_report.report_marked_warning(
            repo_root, cause = PluginErrorCause.QUEUED_JOB_CANCEL_FAILED,
            incident = _cancel_incident(expert, job_id), detail = detail,
        )
      raise

  # Contract:
  # The hops (release owner, open release, accepted verdict) MUST run whenever the change that
  # raises them was durably recorded, after the commit of the final write of a dispatching call,
  # and the first two after the stamp commit of a call that resolves no trigger. When the runtime
  # record that follows the commit (stale bundle retirement, job marker, wake, cursor, stage-lag
  # record) raises, the hops still run and that error then propagates.

  # the runtime record of the wake follows the commit. The hops run whatever becomes of that
  # record, since the crossing they report is durably recorded by now
  try:
    if stale:
      # the finished bundle is retired, so its dedup key stops matching every future tick
      gate_dispatch.consume_stale_job(repo_root, expert, job_id)

    # a fresh dispatch is tracked so the active-job guard blocks a second concurrent one; the wake
    # that carried this tick is consumed so it cannot fire a second coordinator. The flag values
    # consume on two terms: `job-done` only when it actually won resolution (`trigger == JOB_DONE`)
    # — a wake this tick preempted (a command, an answer) keeps its flag and fires on a later tick.
    # `declined`, `tick-pending` and `edit-moved` are consumed on ANY dispatch of this asset, whichever
    # trigger won: `declined` and `edit-moved` carry no trigger identity of their own to wait for, and
    # every coordinator job is owed every ticked launch row, so leaving any of them set past a dispatch
    # that already covers it would just re-redeem it next tick
    changes: dict[str, dict | list | str | None] = {}
    if not stale:
      changes[JobMarker.COORDINATOR_JOB] = {
          JobMarker.TRIGGER: trigger, JobMarker.EXPERT: expert, JobMarker.JOB_ID: job_id,
      }
    if trigger == CoordinatorTrigger.JOB_DONE or redeemed_wake in _ANY_DISPATCH_WAKES:
      changes[JobMarker.PENDING_WAKE] = None
    if changes:
      spec_job_markers.update(repo_root, asset_note, changes)

    # the job is settled only now, tracked by the record above or retired as stale, so a cancel of
    # it that an earlier tick could not make is no longer an open matter; a record that raised
    # leaves the matter open for the next call to judge by the job's real state. With nothing
    # remembered this spawns nothing
    error_report.resolve_marked(repo_root, _cancel_incident(expert, job_id))

    # the job reads the note as it now stands, so a wake an earlier change could not deliver is owed no more
    error_report.resolve_marked(repo_root, f"{PluginIncident.WAKE}{_to_rel_path(repo_root, asset_note)}")

    # Decision: what the job lacks is reported, not written into the note — the operator's journal carries what the
    # operator did and what became of it, and a missing file is a fault of the setup.

    # what the queued job lacks is reported as an incident of the note, and a dispatch that lacked nothing closes it
    if not stale:
      job_warnings.report(repo_root, asset_note, job_warnings.COORDINATOR_STEP, warnings)

    # the cursor moves so the handled item's commit never re-fires a later lookback — a retired
    # trigger counts as handled too
    _stamp_dispatch_cursor(repo_root, asset_note, item.get(_ITEM_SHA))

    # a lagging document this wake fired over has spent its one wake; the next finish only reports
    if lag_docs:
      gate_tick.record_stage_lag_wake(repo_root, asset_note, lag_docs)
  finally:
    # an approval crossing wakes the release owner's level coordinator only after this asset's own
    # dispatch has landed, one hop, best-effort, so a broken release owner can't strand it (N2)
    if owner_edge_crossed:
      _wake_resolved_owner(repo_root, owner_note, asset_dir)

    # a member's cancellation, or a crossing that moves the asset into or out of the delta, changes what the open
    # release builds, so that release is told too
    if member_cancel_crossed or delta_crossed:
      _wake_open_release(repo_root, asset_note, key = hop_key, members_only = not delta_crossed)

    # an accepted verdict wakes the open release carrying the asset, and the owner on a re-approved start
    # document; a release a crossing already told is not told twice
    if accepted_docs:
      _wake_on_accepted_verdict(repo_root, asset_dir, asset_note, key = hop_key, owner_note = owner_note,
                                start_reapproved = start_reapproved, owner_woken = owner_edge_crossed,
                                release_woken = member_cancel_crossed or delta_crossed)

      # a change whose cascade waits for this asset is told its document was approved
      _wake_waiting_changes(repo_root, asset_dir)

  # this tick's own trigger was retired, not dispatched
  if stale:
    return { TickAction.ACTION: TickAction.DISPATCH_STALE, TickAction.TRIGGER: trigger, TickAction.JOB_ID: job_id }

  # the fresh dispatch this tick queued
  return {
      TickAction.ACTION: TickAction.DISPATCHED,
      TickAction.TRIGGER: trigger,
      TickAction.EXPERT: expert,
      TickAction.JOB_ID: job_id,
      TickAction.WARNINGS: warnings,
  }


def _follow_moved(path: Path) -> Path:
  """
  Name where a changed file lies now, when the asset around it moved on or off a shelf after the change.

  Args:
    path: The changed file's absolute, resolved path.

  Returns:
    The file's present path; the path as given when the file lies there, or is found nowhere.
  """
  return asset_shelves.locate(Path.cwd().resolve(), path) or path


def _find_all_owners(changed: list[Path]) -> list[Path]:
  """
  Find the status notes of the assets that hold some changed files.

  Args:
    changed: The changed files' absolute, resolved paths.

  Returns:
    The notes, each once.
  """
  top = Path.cwd().resolve()
  owners = ( _find_owner_status_note(path.parent, top) for path in changed )
  return list(dict.fromkeys(note for note in owners if note is not None))


def has_unseen_operator_edit(repo_root: Path, asset_note: Path) -> bool:
  """
  Tell whether the operator changed an asset in a way that wakes its coordinator after it was last dispatched on.

  Args:
    repo_root: The repository root.
    asset_note: The asset's status note.

  Returns:
    True when such a commit is there; False when every commit since only reworded the asset's documents or touched
    an asset inside it, without a recorded dispatch to compare with, and when git cannot read the commits since it.

  Raises:
    OSError: When git cannot be run or the asset's files cannot be read.
  """
  # guard: without a recorded dispatch there is nothing to compare with
  if ( cursor := _read_dispatch_cursor(repo_root, asset_note) ) is None:
    return False

  # the same judgement a tick makes: an operator's commit that only rewords the documents wakes nobody
  scope = [ _to_rel_path(repo_root, asset_note.parent) ]
  return bool(_query_operator_commits(repo_root, f"{cursor}..{_GIT_HEAD}", scope)) and \
      not _is_text_only_window(repo_root, asset_note, cursor)


def find_all_unseen_edits(repo_root: Path, assets: Iterable[Path]) -> list[Path]:
  """
  Find the assets, those inside the given ones included, that an operator's commit still waits to wake.

  Args:
    repo_root: The repository root.
    assets: The asset folders.

  Returns:
    The folders with such a commit, each once.

  Raises:
    OSError: When git cannot be run or a note cannot be read.
  """
  folders = dict.fromkeys(Path(folder) for asset in assets for folder, _dirs, _files in os.walk(asset))
  return [
      folder for folder in folders
      if asset_settle.is_asset(folder) and has_unseen_operator_edit(repo_root, folder / f"{folder.name}.md")
  ]


def wake_moved(repo_root: Path, edited: Iterable[Path]) -> None:
  """
  Wake the coordinators of assets that moved before an operator's commit on them was dispatched.

  Notes:
    - Queues a job and commits as any dispatch does; a halted asset, or one busy with a job, gets none.
    - A wake that fails is named on stderr, left for the next collect sweep and not raised, and the assets after it
      are still woken.

  Args:
    repo_root: The repository root.
    edited: The asset folders as they were before the move; one still there is left to the watch, and one found
      nowhere is passed over.
  """

  # Domain(spec.lifecycle):
  # # An edit made just before a move is not lost
  # The watch finds an edit by the folder it was made in, and passes over a file that is no longer there. When an
  # asset leaves for its place before the watch has come to the edit, nothing would tell the coordinator about it.
  # So the coordinator is woken at the new place and reads the asset as it stands, the edit included. A wake that
  # does not get through is made again until it does.

  for asset in edited:
    # guard: an asset that stayed is still found by the watch
    if asset.exists() or ( place := asset_shelves.locate(repo_root, asset) ) is None:
      continue
    note = place / f"{place.name}.md"

    # the wake is recorded before it is made, because no commit under the new path carries the edit: one that fails
    # is delivered by the next collect sweep; a finished job's own wake is delivered there already
    try:
      if spec_job_markers.read(repo_root, note).get(JobMarker.PENDING_WAKE) != JobMarker.JOB_DONE:
        spec_job_markers.update(repo_root, note, { JobMarker.PENDING_WAKE: JobMarker.EDIT_MOVED })
      coordinator_dispatch(note, {}, swept_wake = True)
    # waiver: the move has landed, so a failed wake stops neither the caller nor the next wake; the collect sweep
    # that makes it again fails, and so reaches the error ledger, for as long as the cause lasts
    except Exception as error:  # pylint: disable=broad-exception-caught
      sys.stderr.write(f"asset-place: wake after the move failed: {error!r}\n")


@contextlib.contextmanager
def keep_edits(assets: Collection[Path]) -> Iterator[None]:
  """
  Hold a block that may move assets, and wake each moved one an operator's commit still waited on before it.

  Notes:
    - The wakes run when the block ends, by an exception too; each queues a job and commits as any dispatch does.
    - A failure to read the history or to wake is reported and not raised; after a failed read no wake follows.

  Args:
    assets: The asset folders as they are before the block, resolved, all of one catalog.

  Returns:
    A context manager that yields nothing.
  """
  repo_root: Path | None = None
  edited: list[Path] = []

  # the commits are read before the move, because none is found by the new path
  try:
    if ( first := next(iter(assets), None) ) is not None:
      repo_root = flip_gate.repo_root(first)
      edited = find_all_unseen_edits(repo_root, assets)
  # waiver: the marks are already committed, so a failed look at the history never keeps the asset from its place
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"asset-place: {error!r}\n")

  # the wakes follow whatever the block did
  try:
    yield
  finally:
    if repo_root is not None:
      wake_moved(repo_root, edited)


def settle_and_wake(assets: Collection[Path]) -> dict[Path, Path]:
  """
  Move finished or reopened assets to their places, keeping an operator's commit that still waits on them.

  Such a commit is one nobody has judged yet. The coordinator of a moved asset that has one is woken at the new
  place.

  Notes:
    - Commits the moves; a wake queues a job and commits as any dispatch does.
    - A failure to read the history, to move or to wake is reported and not raised. After a failed read of the
      history no wake follows; a failed wake leaves the move in place.

  Args:
    assets: The asset folders, resolved, all of one catalog.

  Returns:
    The former folder of each given asset that lies elsewhere now, mapped to its new one, an asset carried along by
    the one around it included.

  Raises:
    WorkerTerminated: When a SIGTERM arrived while a move was being made, in a worker that holds terminations.
  """
  with keep_edits(assets):
    return asset_settle.settle_quietly(assets)


def _is_settled(repo_root: Path, sha: object, asset: Path) -> bool:
  """
  Tell whether no operator committed to an asset after the range a tick was raised for.

  Args:
    repo_root: The repository root.
    sha: The last commit of that range; anything but a sha bounds nothing.
    asset: The asset folder.

  Returns:
    False when git names such a commit, so the next tick has to find the asset in place; True otherwise, also when
    `sha` bounds nothing or git cannot read the commits after it.

  Raises:
    OSError: When git cannot be run.
  """
  return not isinstance(sha, str) or not sha or \
      not _query_operator_commits(repo_root, f"{sha}..{_GIT_HEAD}", [ _to_rel_path(repo_root, asset) ])


def _rekey_to_own_commit(repo_root: Path, item: dict, rel_path: str) -> dict:
  """
  Re-key a grouped item's commit fields to the last commit touching one of its own paths.

  The lookup is bounded at the item's own `sha`, so a retried item never picks up a commit
  newer than its range.

  Notes:
    - Spawns one `git log` subprocess in `repo_root` per call.

  Args:
    repo_root: The repository root to run `git` in.
    item: The grouped git-watch item, or an orphan's single-path derivation of it.
    rel_path: The repo-relative path (an asset dir, or an orphan file) to key the commit off.

  Returns:
    A copy of `item` with the three commit fields replaced; `item` itself when git knows no
    commit touching `rel_path` (a path outside history, or a range sha rewritten away).
  """

  # Domain(spec.lifecycle):
  # # Each asset of a batch is judged by its own last commit
  # A batch of changed paths arrives attributed to one commit, the last of the scanned range, and
  # that commit may belong to a different asset entirely. The wake triggers read the commit's
  # author to tell an operator's edit from the system's own, so an asset whose only change was
  # the system's would wake on another asset's operator edit if the batch's attribution were
  # taken at face value. Each owner is therefore re-attributed to the last commit touching its
  # own folder before its triggers are judged, and that lookup never reaches past the batch's
  # own commit, so a batch retried later still judges the state it was raised for.

  # bounded at the range tip when the item carries one; an unknown tip (rewritten history)
  # makes git fail, and the item keeps the range-level fields rather than losing the tick
  sha = item.get(_ITEM_SHA)
  head = subprocess.run(
      [ "git", "log", "-1", "--format=%H%x00%an%x00%ae", *([ sha ] if isinstance(sha, str) and sha else []),
        "--", rel_path ],
      cwd = str(repo_root), capture_output = True, text = True, check = False, encoding = "utf-8",
      errors = _DECODE_ERRORS,
  )

  # guard: no commit to key off — the range-level fields stay
  if head.returncode != 0 or not head.stdout.strip():
    return item
  own_sha, name, email = head.stdout.strip().split("\x00", 2)
  return { **item, _ITEM_SHA: own_sha, _ITEM_AUTHOR_NAME: name, _ITEM_AUTHOR_EMAIL: email }


def _find_deleted_path_owner(repo_root: Path, deleted: Path) -> Path | None:
  """
  Resolve the coordinated folder-note that still owns the place a deleted file lay.

  Args:
    repo_root: The repository root the content root and the product records resolve under.
    deleted: The deleted file's absolute, resolved path.

  Returns:
    The owning note on disk — the note a live document there would resolve to, else the nearest
    asset status note above it, else the owning product's level note — or None when none exists.
  """

  # Domain(spec.lifecycle):
  # # A deleted document wakes whoever still owns its place
  # Removing a document is an edit to whatever coordinates the place it lay in. While the asset
  # folder still stands, its own status record is that owner and has to notice its launch rows
  # and brief have gone stale. When the whole asset was removed with it, nothing at the asset's
  # level is left to notice, so the product the asset belonged to is the owner instead and
  # refreshes its own picture of what it holds. A system document deleted from the catalog root
  # wakes the catalog root's own record; any other deletion no product owns concerns nobody.

  # the note a live document in the same place would resolve to, while it still coordinates
  owner = _resolve_owner_note(repo_root, deleted)
  if owner.is_file():
    frontmatter, _ = flip_gate.parse_frontmatter(owner.read_text(encoding = "utf-8"))
    role = frontmatter.get(SpecKey.ROLE)
    if role == _SPEC_ROLE_STATUS or role in LEVEL_ROLES:
      return owner

  # the nearest asset still standing above the deleted place (an attachment folder, a nested asset)
  if (status_note := _find_owner_status_note(deleted.parent, spec_paths.spec_content_root(repo_root).resolve())):
    return status_note

  # no asset is left over the place — the owning product's level note, when it exists
  _, record = resolve_product.resolve_product_by_path(repo_root, _to_rel_path(repo_root, deleted))
  level_note = _resolve_product_note_path(repo_root, record) if isinstance(record, dict) else None
  return level_note if level_note is not None and level_note.is_file() else None


def _dispatch_deleted_path(deleted: Path, item: dict) -> dict:
  """
  Run the dispatch for one deleted path — an operator edit on the note that still owns its place.

  Args:
    deleted: The deleted file's absolute, resolved path.
    item: The git-watch item the path came from (its commit fields ride into the dispatch).

  Returns:
    The tick's result dict; `{"action": "noop"}` when the deletion is bot-authored or no
    coordinated note owns the deleted place.
  """
  # guard: a bot-authored deletion is the system's own housekeeping — no later commit can bury an
  # operator's deletion of the same path, so the item's own author is the deletion's author
  if _BOT_MARK in item.get(_ITEM_AUTHOR_EMAIL, ""):
    return { TickAction.ACTION: TickAction.NOOP }

  # the deleted file's own folder may be gone too, so git runs in the nearest one still standing
  standing = next(folder for folder in deleted.parents if folder.is_dir())

  # guard: no coordinated note owns the deleted place
  if (owner := _find_deleted_path_owner(flip_gate.repo_root(standing), deleted)) is None:
    return { TickAction.ACTION: TickAction.NOOP }

  # an ordinary operator-edit wake on the owner — the deleted file has no frontmatter to read
  return coordinator_dispatch(owner, item)


def _dispatch_single_path(changed: Path, item: dict) -> dict:
  """
  Run the single-file dispatch for one changed path — a document or a folder-note.

  A document basename, or a product's release plan, resolves to the folder-note that owns it, by where the file lies;
  every other match IS the folder-note the routine's own `any_of` member selected. The owner's
  own role then picks the ladder: an asset's status note runs the asset one, a product's or the
  catalog root's level note the level one, and a note carrying neither is nobody's object. A path
  that no longer exists is a deletion and wakes the note that still owns its place instead. A part of a document
  stands for that document.

  Args:
    changed: The changed file's absolute, resolved path.
    item: The git-watch item the path came from (its commit fields ride into the dispatch).

  Returns:
    The tick's result dict; `{"action": "noop"}` on every guard (no owning note, a note without
    a coordination role, a part whose document is gone, a document of the other ladder, a deletion that is
    bot-authored or that no coordinated note owns).
  """
  # a path that no longer exists is a deletion, routed to whichever note still owns where it lay
  if not changed.is_file():
    return _dispatch_deleted_path(changed, item)

  # a part stands for the document it belongs to, while an attachment with a type of its own stands for itself
  if not spec_doc_types.is_ladder_document(changed):
    changed = _find_whole(changed)[-1]

  # guard: a part whose document is gone belongs to nobody
  if not changed.is_file():
    return { TickAction.ACTION: TickAction.NOOP }

  # a document basename resolves to the folder-note that owns it, by where the document lies;
  # every other match IS the folder-note the routine's own `any_of` member selected
  repo_root = flip_gate.repo_root(changed.parent)
  is_document = spec_doc_types.is_ladder_document(changed) or changed.name in LevelDoc.BASENAMES
  owner = _resolve_owner_note(repo_root, changed) if is_document or release_plan.is_plan_file(changed) else changed

  # guard: no folder-note owns this path (a bare folder, or a race with a deletion) — nothing
  # this worker tracks a coordinator job against
  if not owner.is_file():
    return { TickAction.ACTION: TickAction.NOOP }

  # the owner's own role picks the ladder: an asset's status note runs the asset one, a product's
  # or the catalog root's level note the level one, and a note carrying neither is nobody's object
  frontmatter, _ = flip_gate.parse_frontmatter(owner.read_text(encoding = "utf-8"))
  role = frontmatter.get(SpecKey.ROLE)

  # guard: a note carrying no coordination role is nobody's object
  if role != _SPEC_ROLE_STATUS and role not in LEVEL_ROLES:
    return { TickAction.ACTION: TickAction.NOOP }

  # guard: a document belonging to the OTHER ladder is not one this note tracks — the level set
  # and the asset predicate overlap on `design.md` / `tech.md`, so the union that found the owner
  # must be narrowed by the owner's own role here (a level note's basenames, the asset predicate
  # otherwise)
  if is_document and not spec_doc_types.is_ladder_document(
      changed, LevelDoc.BASENAMES if role in LEVEL_ROLES else None):
    return { TickAction.ACTION: TickAction.NOOP }

  # the changed document, when the tick named one rather than the note itself
  doc = changed if is_document else None
  if role == _SPEC_ROLE_STATUS:
    return coordinator_dispatch(owner, item, sibling_doc = doc)
  return coordinator_dispatch(owner, item, level_doc = doc)


def main(argv: list[str]) -> int:
  """
  Run one coordinator-dispatch tick from the command line, stopping cleanly when the runtime asks the worker to stop.

  Guarantees:
    - A SIGTERM never leaves the asset's status note written and uncommitted: a write under way is committed or put
      back first.
    - A SIGTERM ends the tick with exit code 143 and one stderr line, never a traceback.

  Args:
    argv: The command-line arguments after the verb.

  Returns:
    The tick's own exit code, or 143 when the worker was asked to stop.
  """

  # Contract:
  # A SIGTERM ends the tick with exit code 143 and one stderr line, never a traceback, and a status note write under
  # way is committed or put back before the worker exits.

  # the runtime asks a worker that outlived its timeout to stop before it kills it; the handler turns that request
  # into an exception the note writes roll back on, or hold back until their commit lands
  TerminationHold.install()
  try:
    return _run_tick(argv)
  except WorkerTerminated as stop:
    sys.stderr.write(f"coordinator-dispatch: {stop}; the tick stopped, its unfinished items are owed to the next\n")
    return _TERMINATED_EXIT


def _run_tick(argv: list[str]) -> int:
  """
  Run one coordinator-dispatch tick for `main` and print its result as JSON.

  Invoked by the `lazy-spec.asset-coordinator-watch` git-watch routine as `coordinator-dispatch
  <item-json>` — one call per tick under the routine's default `group: "all"`, per
  `routine_types.dispatch_git`'s `command:` sub-shape (`[*resolved_cmd, json.dumps(item)]`,
  spawned with `cwd = repo`). The item carries one of two shapes: a grouped
  `{dir, paths, sha, author_name, author_email}` item names a directory — the repo root (`.`)
  by default, a matched directory under a consumer's own `group: "dir"` or glob list — and
  every one of its changed members at once. Each member climbs from its own folder to the
  group's dir looking for the nearest status folder-note; a member an owner is found for joins
  that owner's one dispatch, keyed to the last commit touching that owner's own dir rather than
  the range tip the item names (which may be another asset's commit), and a member no status
  note owns — a product's or the catalog root's own level document, a bare group folder's
  own note, or a file of an asset folder deleted whole (its status note deleted too), which wakes
  the owning product's level note — is instead dispatched one by one through the same route a
  single-file item takes.
  A group where every member falls into neither bucket (the item's `paths` holds no usable
  string entry) is skipped. A dispatch that raises, or a member whose owner cannot be resolved,
  does not stop the tick: the rest of the owners and orphans still run, and the worker then
  prints `{"failed_paths": [...]}` — the failed owners' members, the failed orphans and the
  members with no resolvable owner — as the LAST stdout line and exits 1, so the daemon
  retries only those paths. Otherwise (`group: "file"`) the routine's `filter.any_of` matches
  a single changed file, either a status folder-note (`spec_role: status`) OR an authored
  document carrying a non-null `spec_doc_type` — `item["path"]` names whichever one matched. A
  sibling-doc item is resolved to its OWNING asset's status folder-note (the Obsidian
  folder-note convention, `<dir>/<dir>.md`) before dispatch; a document lying directly in a
  product's spec path (a product-root `tech.md` / loose `design.md`) or in the content root
  resolves to that product's, or the catalog root's, level note and runs the level ladder. Only
  a document no coordinated note owns is skipped.

  A document parked at `spec_stage: deferred` is dispatched on like any other changed path — the
  owning note still needs its gates, brief, and launch rows put in order. What a parked document
  never does is carry a `review_result` transition, so a bot-authored commit landing nothing
  but its verdict reaches no trigger at all.

  Once its dispatches are over, an asset they were for that is not at its place moves there, unless something holds
  it; an asset with a failed member waits for the retry.

  Guarantees:
    - When at least one owner or orphan dispatch raised, or a member's owner could not be resolved, the last
      stdout line is a JSON object whose `failed_paths` names exactly the failed member paths, and the exit
      code is 1.
    - A group member whose owner cannot be resolved is never silently dropped: it is reported under
      `failed_paths` as well, and it does not stop the dispatch of the other members.

  Args:
    argv: Command-line arguments, excluding the program name — the item JSON as the one positional argument
      and an optional `--release-start <note path>`, with which the item JSON is not read at all.

  Returns:
    Exit code. With `--release-start` the release's status note is woken with the release-start trigger, the
    dispatch result is printed as one JSON line, and the exit code is 0 whatever that result says, a refused
    dispatch included. Without it: 2 when the item JSON is malformed or carries neither a usable `dir` nor a usable
    `path`; 1 when at least one owner's or orphan's dispatch of a grouped item raised, or a member's owner
    could not be resolved (the `failed_paths` line printed last); 0 on every other path. A path that no
    longer exists wakes the note that still owns its place — the asset's status note, or the owning product's level
    note when the asset folder is gone too — and is a noop only when the deletion is bot-authored
    or no note owns it; a path resolving to a doc this worker never tracks a coordinator job
    against is a noop as well.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs coordinator-dispatch")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("item_json", type = str, nargs = "?", default = "")
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--release-start", default = "",
                      # waiver: one-off human-facing message -- argparse help text
                      help = "a release's status note to wake with the release-start trigger, no git item")
  args = parser.parse_args(argv)

  # the downward release-start hop names a note and carries no git item at all
  if args.release_start:
    print(json.dumps(coordinator_dispatch(
        (Path.cwd() / args.release_start).resolve(), {}, release_start = True,
    )))
    return 0

  # parse the git-watch item and pull out the changed file's path
  try:
    item = json.loads(args.item_json)
  except json.JSONDecodeError:
    sys.stderr.write(f"malformed git-watch item JSON: {args.item_json!r}\n")
    return 2
  raw_dir = item.get(_ITEM_DIR) if isinstance(item, dict) else None

  # a grouped `{dir, paths, ...}` item is split by owner — each member path climbs to the
  # nearest status folder-note at or below the group's dir — and every owner gets one dispatch
  # over its own members; the single-file `path` form below arrives only from a routine that
  # declared `group: "file"`
  if isinstance(raw_dir, str) and raw_dir:
    group_dir = (Path.cwd() / raw_dir).resolve()
    raw_paths = item.get(_ITEM_PATHS, [])

    # every member is resolved exactly once: a member whose owner could not even be resolved
    # failed before any dispatch — it joins the retry list up front, and the owners and orphans
    # that did resolve are still dispatched
    pairs, unresolved = _resolve_group_members(group_dir, raw_paths)
    owners = _group_members_by_owner(pairs)

    # a member with no status note over it — a product's or the catalog root's own level
    # document, a bare group folder's note, or a file of an asset folder deleted whole — is
    # dispatched as the single-file item it would have been ungrouped
    orphans = [ member for member, owner in pairs if owner is None ]

    # guard: the item names no usable member path at all — nothing this worker tracks a
    # coordinator job against
    if not owners and not orphans and not unresolved:
      print(json.dumps({ TickAction.ACTION: TickAction.NOOP }))
      return 0

    # the member paths that failed — those that could not be resolved, joined below by those whose dispatch
    # raised; the daemon's retry unit narrows to exactly these
    failed_paths: list[str] = [ _to_rel_path(Path.cwd(), member) for member in unresolved ]
    for asset_note, members in owners.items():
      # the owner's own narrowed item: its dir, its members only, and the commit fields re-keyed to
      # the last commit touching ITS dir — the group's fields name the range tip, which may be
      # another asset's operator commit and would otherwise fire operator-edit on this one
      owner_dir = _to_rel_path(Path.cwd(), asset_note.parent)
      owner_paths = [ _to_rel_path(Path.cwd(), member) for member in members ]

      # the status note itself is never one of its own sibling members
      siblings = [ member for member in members if member != asset_note ]
      try:
        owner_item = _rekey_to_own_commit(
            Path.cwd(), { **item, _ITEM_DIR: owner_dir, _ITEM_PATHS: owner_paths }, owner_dir,
        )
        result = coordinator_dispatch(asset_note, owner_item, group_members = siblings)
      # waiver: the tick's per-owner error boundary — one broken asset must not stop the rest
      except Exception as error:
        sys.stderr.write(f"coordinator-dispatch: {owner_dir}: {error!r}\n")
        failed_paths.extend(owner_paths)
        continue
      print(json.dumps(result))

    # the orphans go one by one through the single-path route, under the same error boundary
    for orphan in orphans:
      # the orphan's own repo-relative path replaces the group's member list on the item it is
      # dispatched with: the buried-operator-commit rescue reads `path` and never `paths`, so
      # the raw grouped item would leave it with no history to scan and no operator edit to find
      orphan_path = _to_rel_path(Path.cwd(), orphan)
      try:
        orphan_item = _rekey_to_own_commit(Path.cwd(), { **item, _ITEM_PATH: orphan_path }, orphan_path)
        result = _dispatch_single_path(orphan, orphan_item)
      # waiver: the tick's per-orphan error boundary — one broken document must not stop the rest
      except Exception as error:
        sys.stderr.write(f"coordinator-dispatch: {orphan_path}: {error!r}\n")
        failed_paths.append(orphan_path)
        continue
      print(json.dumps(result))

    # an operator's hand-set mark was judged above, so the asset may leave for its place now; one that holds a path
    # the tick failed on waits for the retry, which names the path as it is now
    settle_and_wake([
        note.parent for note in owners
        if not any(Path(failed).is_relative_to(_to_rel_path(Path.cwd(), note.parent)) for failed in failed_paths)
        and _is_settled(Path.cwd(), item.get(_ITEM_SHA), note.parent)
    ])

    # every dispatch ran clean — nothing for the daemon to retry
    if not failed_paths:
      return 0

    # Contract:
    # When at least one owner or orphan dispatch raised, the LAST line on stdout is a JSON
    # object whose `failed_paths` names exactly the member paths that failed, and the exit
    # code is 1; the daemon narrows its retry to those paths. A group member whose owner
    # cannot be resolved is never silently dropped: it is reported under `failed_paths` as
    # well, and it does not stop the dispatch of the other members.

    # the partial-failure line the daemon reads: LAST on stdout, paired with a non-zero exit
    print(json.dumps({ _FAILED_PATHS: failed_paths }))
    return 1

  # the single-file `changed_files` form — the routine's other `any_of` member
  raw_path = item.get(_ITEM_PATH) if isinstance(item, dict) else None

  # guard: neither shape a git-watch item takes carries anything to dispatch on
  if not isinstance(raw_path, str) or not raw_path:
    sys.stderr.write(f"git-watch item carries no {_ITEM_DIR!r} or {_ITEM_PATH!r}: {item!r}\n")
    return 2

  # the daemon spawns this command with cwd = repo root (routine_types.dispatch_git), so a
  # relative item path resolves against the current directory
  changed = _follow_moved((Path.cwd() / raw_path).resolve())

  # print the tick's result as JSON on stdout, where the daemon reads it
  print(json.dumps(_dispatch_single_path(changed, item)))
  settle_and_wake([ note.parent for note in _find_all_owners([ changed ])
                    if _is_settled(Path.cwd(), item.get(_ITEM_SHA), note.parent) ])
  return 0


def main_recheck_state(argv: list[str]) -> int:
  """
  Run `recheck-state` from the command line: wake an asset's coordinator to judge its state afresh.

  Guarantees:
    - The exit code is 0 only when the dispatch answered `dispatched` or `noop`.
    - Every other dispatch answer (`refused`, `dispatch-stale`) exits 2 with that answer printed as the one JSON
      object on stdout.
    - A missing status note or a raised dispatch exits 2 with one JSON object carrying an `error` key.

  Args:
    argv: Command-line arguments, excluding the program name — the asset folder or its status note, and an
      optional `--cwd` a relative path is read against.

  Returns:
    Exit code: 0 when the dispatch answered `dispatched` or `noop`; 2 for any other dispatch answer (`refused`,
    `dispatch-stale`), with the answer printed; 2 with a JSON `error` object when the note is missing or the
    dispatch raised.
  """

  # Contract:
  # The exit code is 0 only when the dispatch answered `dispatched` or `noop`. Every other dispatch
  # answer (`refused`, `dispatch-stale`) exits 2 with that answer printed as the one JSON object on
  # stdout. A missing status note or a raised dispatch exits 2 with one JSON object carrying an
  # `error` key.

  # waiver: argparse CLI signature, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-specs recheck-state")
  # waiver: argparse CLI signature, not domain keys
  parser.add_argument("asset", type = Path)
  # waiver: argparse CLI signature, not domain keys
  parser.add_argument("--cwd", type = Path, default = None)
  args = parser.parse_args(argv)

  # the status note the argument names: the note itself, or the note named after the folder
  target: Path = args.asset if args.asset.is_absolute() or args.cwd is None else args.cwd / args.asset
  target = target.resolve()
  note = target if target.suffix == _RECHECK_NOTE_SUFFIX else target / f"{target.name}{_RECHECK_NOTE_SUFFIX}"

  # guard: the status note must exist
  if not note.is_file():
    print(json.dumps({ _RECHECK_ERROR: f"no status folder-note: {note}" }))
    return _RECHECK_EXIT_FAILED

  # the recheck wake, a failure answered as an error object
  try:
    answer = coordinator_dispatch(note, {}, state_recheck = True)
  # waiver: the verb's boundary — any failure of the dispatch leaves as exit 2 with an `error` object
  except Exception as error:  # pylint: disable=broad-exception-caught
    print(json.dumps({ _RECHECK_ERROR: f"{type(error).__name__}: {error}" }))
    return _RECHECK_EXIT_FAILED

  # the answer goes to stdout; anything but a queued or unneeded recheck exits 2
  print(json.dumps(answer))
  return 0 if answer.get(TickAction.ACTION) in _RECHECK_ACCEPTED else _RECHECK_EXIT_FAILED


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
