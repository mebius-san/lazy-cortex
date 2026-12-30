"""
Names the modules of the upstream mirror share: note vocabularies, settings keys, folder names and section headings.
"""
from __future__ import annotations

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class UpstreamRole:
  """
  Roles of the notes the mirror writes.

  Attributes:
    UNIT: The `spec_role` value marking a file as an upstream unit's own note — distinct
      from any canon folder-note the mirrored `source/` tree may itself carry.
    SOURCE: The `spec_role` value marking a file as one configured source's own repo-level
      folder-note (`<repo-key>/<repo-key>.md` in the mirror) — fetch status plus a live
      Dataview summary of its units, distinct from any one unit's own note.
  """

  # The `spec_role` value marking a file as an upstream unit's own note — distinct from any canon folder-note the
  # mirrored `source/` tree may itself carry.
  UNIT = "upstream-unit"
  # The `spec_role` value marking a file as one configured source's own folder-note (`<repo-key>/<repo-key>.md`
  # in the mirror) — fetch status plus a live Dataview summary of its units, distinct from any one unit's own note.
  SOURCE = "upstream-source"


# ----------------------------------------------------------------------------------------
class UpstreamStatus:
  """
  Closed vocabulary of `spec_upstream_status` values an upstream unit's note carries.

  Attributes:
    NEW: Landed, never processed.
    DRIFTED: Source diverged from the last processed snapshot.
    IN_REVIEW: A request is open on this unit; frozen against the fetch phase.
    POSTPONED: The operator toggled this exact source state as skipped.
    PROCESSED: Processed, no divergence from source.
    ORPHANED: The unit's directory disappeared from the source tree.
    INVALID: The unit's directory carries no markdown file.
    EXCLUDED: The unit's path fell out of the mount's `units` glob or into `exclude`.
  """

  # Domain(pilot.upstream):
  # # Most upstream statuses recompute every pass; two stay frozen
  # An upstream unit's own status is normally free to be recomputed from scratch on every pass —
  # nothing about a prior pass constrains what the next one may conclude. Two statuses are the
  # exception. A unit under an open request is frozen against recomputation entirely, because the
  # request already owns deciding what happens to it next; a unit the operator postponed stays
  # frozen only as long as the source content it was postponed against has not itself moved on —
  # once the source changes again, the postponement no longer applies to the same thing it was
  # given for, and the unit is free to be judged fresh.

  # Landed, never processed.
  NEW = "new"
  # Source diverged from the last processed snapshot.
  DRIFTED = "drifted"
  # A request is open on this unit; frozen against the fetch phase.
  IN_REVIEW = "in-review"
  # The operator toggled this exact source state as skipped.
  POSTPONED = "postponed"
  # Processed, no divergence from source.
  PROCESSED = "processed"
  # The unit's directory disappeared from the source tree.
  ORPHANED = "orphaned"
  # The unit's directory carries no markdown file.
  INVALID = "invalid"
  # The unit's path fell out of the mount's `units` glob or into `exclude`.
  EXCLUDED = "excluded"


# Statuses frozen against the fetch/detect phase: a unit in review is never re-fetched or re-detected.
UPSTREAM_FROZEN_STATUSES = frozenset({ UpstreamStatus.IN_REVIEW })


# ----------------------------------------------------------------------------------------
class UpstreamKey:
  """
  Frontmatter keys carried by an upstream unit's own folder-note.

  Attributes:
    STATUS: The `spec_upstream_status` key — one of `UpstreamStatus`'s closed set.
    REQUEST: The `spec_upstream_request` key naming the active request path; present only
      while `STATUS` is `UpstreamStatus.IN_REVIEW`, written when the request is opened.
    POSTPONED_HASH: The `spec_upstream_postponed_hash` key — content hash of the exact source state the operator
      postponed; present only while `STATUS` is `UpstreamStatus.POSTPONED`. Written by the fetch/detect phase
      when it finds the `Postpone` box ticked; dropped once the source state no longer matches it or the operator
      unticks the box.
    REVISION: The `spec_upstream_revision` key — informational source commit SHA the unit's
      `source/` was last synced from, used to build forge blob links.
  """

  # The `spec_upstream_status` key — one of `UpstreamStatus`'s closed set.
  STATUS = "spec_upstream_status"
  # The `spec_upstream_request` key naming the active request path; present only while `STATUS` is
  # `UpstreamStatus.IN_REVIEW`, written when the request is opened.
  REQUEST = "spec_upstream_request"
  # The `spec_upstream_postponed_hash` key — content hash of the exact source state the operator postponed; present
  # only while `STATUS` is `UpstreamStatus.POSTPONED`. Written by the fetch/detect phase when it finds the
  # `Postpone` box ticked; dropped once the source state no longer matches it or the operator unticks the box.
  POSTPONED_HASH = "spec_upstream_postponed_hash"
  # The `spec_upstream_revision` key — informational source commit SHA the unit's `source/` was last synced from,
  # used to build forge blob links.
  REVISION = "spec_upstream_revision"


# ----------------------------------------------------------------------------------------
class UpstreamAction:
  """
  Operator action-checkbox labels the fetch/detect phase hangs under an upstream unit
  note's `# Actions` section. `NEW` and `DRIFTED` each carry a primary checkbox plus `POSTPONE` alongside it;
  a unit already `POSTPONED` carries its resume checkbox (the primary label its shadowed content
  status would use) beside a ticked `POSTPONE` box — every other status renders an inert one-line
  note instead.

  Attributes:
    TAKE_INTO_WORK: The checkbox label hung on a `UpstreamStatus.NEW` unit.
    PROCESS_UPDATE: The checkbox label hung on a `UpstreamStatus.DRIFTED` unit.
    POSTPONE: The checkbox label hung alongside the primary one on a `NEW` / `DRIFTED` unit — ticking it freezes
      the unit's exact current content state as `UpstreamStatus.POSTPONED`, a status only the operator sets. An
      already postponed unit shows it ticked; unticking it releases the unit without a request.
  """

  # The checkbox label hung on a `UpstreamStatus.NEW` unit.
  TAKE_INTO_WORK = "Take into work"
  # The checkbox label hung on a `UpstreamStatus.DRIFTED` unit.
  PROCESS_UPDATE = "Process update"
  # The checkbox label hung alongside the primary one on a `NEW` / `DRIFTED` unit — ticking it freezes the unit's
  # exact current content state as `UpstreamStatus.POSTPONED`, a status only the operator sets. An already
  # postponed unit shows it ticked; unticking it releases the unit without a request.
  POSTPONE = "Postpone"


# Closed label set `UpstreamAction` declares — the doctor reads it to FAIL any checkbox label under a
# unit note's `# Actions` section that the set does not hold.
UPSTREAM_ACTION_LABELS = frozenset({
    UpstreamAction.TAKE_INTO_WORK, UpstreamAction.PROCESS_UPDATE, UpstreamAction.POSTPONE,
})


# ----------------------------------------------------------------------------------------
class UpstreamSourceStatus:
  """
  Closed vocabulary of `spec_upstream_fetch_status` values a source note carries.

  Attributes:
    OK: The source's most recent fetch attempt succeeded, or its consecutive failure streak
      has not yet reached `fetch_failure_threshold`.
    FAILING: The source's consecutive failure streak reached `fetch_failure_threshold`; the
      note carries the last fetch error verbatim.
  """

  # The source's most recent fetch attempt succeeded, or its consecutive failure streak has not yet reached
  # `fetch_failure_threshold`.
  OK = "ok"
  # The source's consecutive failure streak reached `fetch_failure_threshold`; the note carries the last fetch error
  # verbatim.
  FAILING = "failing"


# ----------------------------------------------------------------------------------------
class UpstreamSourceKey:
  """
  Frontmatter keys carried by one configured source's own repo-level folder-note
  (`<repo-key>/<repo-key>.md` in the mirror).

  Attributes:
    FETCH_STATUS: The `spec_upstream_fetch_status` key — one of `UpstreamSourceStatus`'s
      closed set.
    FETCH_FAILURES: The `spec_upstream_fetch_failures` key — the consecutive fetch-failure
      streak this source's `fetch_failure_threshold` counts against; reset to `0` by the next
      success.
    FETCH_ERROR: The `spec_upstream_fetch_error` key — the last fetch failure's own message;
      present only while `FETCH_STATUS` is `UpstreamSourceStatus.FAILING`.
    FETCH_LAST_SUCCESS: The `spec_upstream_fetch_last_success` key — the date of the most
      recent successful fetch, informational; absent before the first-ever success.
  """

  # The `spec_upstream_fetch_status` key — one of `UpstreamSourceStatus`'s closed set.
  FETCH_STATUS = "spec_upstream_fetch_status"
  # The `spec_upstream_fetch_failures` key — the consecutive fetch-failure streak this source's
  # `fetch_failure_threshold` counts against; reset to `0` by the next success.
  FETCH_FAILURES = "spec_upstream_fetch_failures"
  # The `spec_upstream_fetch_error` key — the last fetch failure's own message; present only while `FETCH_STATUS` is
  # `UpstreamSourceStatus.FAILING`.
  FETCH_ERROR = "spec_upstream_fetch_error"
  # The `spec_upstream_fetch_last_success` key — the date of the most recent successful fetch, informational; absent
  # before the first-ever success.
  FETCH_LAST_SUCCESS = "spec_upstream_fetch_last_success"



# ----------------------------------------------------------------------------------------
class UpstreamSetting:
  """
  Keys of the `pilot.upstream` settings section, of one source in it and of one mount.
  """

  # Units one tick does work on, shared by every source
  MAX_UNITS = "max_units_per_tick"
  # Bytes above which a source file is not mirrored
  MAX_TEXT_BYTES = "max_text_file_bytes"
  # Consecutive failed fetches after which a source's note reads failing
  FETCH_FAILURE_THRESHOLD = "fetch_failure_threshold"
  # The git URL of a source
  URL = "url"
  # The branch of a source
  BRANCH = "branch"
  # The mounts of a source
  MOUNTS = "mounts"
  # The path inside the source repository a mount roots at
  SOURCE_PATH = "source_path"
  # The globs naming a mount's unit directories
  UNITS = "units"
  # The globs taking matches out of the unit directories
  EXCLUDE = "exclude"


# ----------------------------------------------------------------------------------------
class UnitDir:
  """
  Folders inside one unit's own directory.
  """

  # The current mirror
  SOURCE = "source"
  # The last accepted snapshot
  PROCESSED = "processed"


# ----------------------------------------------------------------------------------------
class SkipKey:
  """
  Fields of one entry of a unit's list of files that were not mirrored.
  """

  # The file's path, relative to the unit
  PATH = "path"
  # Why the file was not mirrored
  REASON = "reason"
  # The file's size in bytes, when it could be read
  SIZE = "size"
  # The file's content hash, when it could be read
  HASH = "hash"


# Characters of a content hash a listing of files that were not mirrored shows.
HASH_DISPLAY_LEN = 12


# ----------------------------------------------------------------------------------------
class NoteHeading:
  """
  Headings of the sections the mirror writes into unit notes, source notes and requests.
  """

  # The operator's choices for a unit
  ACTIONS = "# Actions"
  # Files absent from the current mirror
  SKIPPED_CURRENT = "# Not mirrored (current)"
  # Files absent from the last accepted snapshot
  SKIPPED_PROCESSED = "# Not mirrored (processed)"
  # The former headings of the two lists, only read
  LEGACY_SKIPPED_CURRENT = "# Skipped (current)"
  LEGACY_SKIPPED_PROCESSED = "# Skipped (processed)"
  # The closed requests of a unit
  HISTORY = "# History"
  # The outcome of a source's last fetch
  FETCH_STATUS = "# Fetch status"
  # The units of a source
  UNITS = "# Units"
  # Source directories refused for their names
  INVALID_NAMES = "# Invalid names"
  # The one section of a request opened from a unit
  REQUEST = "# Upstream"
