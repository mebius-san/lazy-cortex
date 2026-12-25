"""
Cross-plugin dispatch for lazycortex-wiki.

Reaches lazycortex-core only through core's published CLI, run as a subprocess,
and never by importing core Python modules.
"""
from __future__ import annotations

from typing import NamedTuple

import hashlib
import json
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import axes as _axes  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import tags as _tags  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import curation_brief as _curation_brief  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Encoding of the JSON exchanged with the core CLI.
_ENCODING = "utf-8"

# Line break that ends a printed part and separates the lines of a block.
_NL = "\n"

# Codec error handler that turns a byte that is not valid text into a replacement mark instead of failing.
_DECODE_LOSSY = "replace"

# lazycortex-wiki reaches lazycortex-core ONLY via its published CLI —
# no Python-import coupling, and no plugin-cache walk: the binary comes
# from the wiki's one core resolver.  See the inter-plugin boundary
# contract for the full pattern.

# ----------------------------------------------------------------------------------------
class CuratorBatchOutcome(NamedTuple):
  """
  What became of one job a curator batch dispatch queued.

  Attributes:
    node_paths: The job's node paths, as the caller's items named them.
    answer: Core's answer to the job's dispatch; `None` when the dispatch failed.
    error: Why the job's dispatch failed; `None` when it was queued.
  """

  # The job's node paths, as the items named them
  node_paths: list[str]
  # Core's answer, absent when the dispatch failed
  answer: dict | None
  # The failure, absent when the job was queued
  error: str | None


# ----------------------------------------------------------------------------------------
class CoreDispatch:
  """
  Thin §1c bridge between lazycortex-wiki and lazycortex-core's CLI.

  Resolves the `lazycortex-core` binary at construction time and exposes the
  job-level operations this plugin needs: queueing expert jobs, and listing,
  reading, and retiring the finished ones it collects itself.

  Guarantees:
    - `lazycortex-core` is reached only through its published CLI binary, never by importing a
      core Python module.

  Attributes:
    EXPERT_NAME: Expert name as it appears in `lazy.settings.json[experts]`.
    EXPERT_DOMAIN_WRITER: Domain-spec writer expert name in `lazy.settings.json[experts]`.
    EXPERT_TAG_CURATOR: Tag-curator expert name in `lazy.settings.json[experts]`.
    EXPERT_TERMS_CURATOR: Terms-curator expert name in `lazy.settings.json[experts]`.
    KIND_CLASSIFY: Payload `kind` value requesting node classification.
    KIND_LINK: Payload `kind` value requesting node linking.
    KIND_DOMAIN_SPEC: Payload `kind` value requesting a domain-spec (re)generation.
    KIND_NORMALIZE_TAGS: Payload `kind` value requesting a surface's tag-value canon.
    INCIDENT_RETIRE_PREFIX: Prefix of the incident key a failed retire of finished jobs folds under, followed by the
      expert.
    CAUSE_TERMS_OPERATOR_NEEDED: Stable cause a document's terms incident carries once a second curator job left it
      open.
    ROW_INCIDENT: Field of a ledger row holding the incident key.
    ROW_CAUSE: Field of a ledger row holding the last reported cause.
    ROW_DETAIL: Field of a ledger row holding the last reported detail.
    CAUSE_TERMS_REFUSED: Stable cause reported for every refused terms-curator operation and unmatched entry of a
      terms-write call that hands errors back, the first call as well as a final one.
    INCIDENT_TERMS_PREFIX: Prefix of the incident key such a report folds under, followed by the terms scope id, a
      colon and the repo-relative path of the document the error concerns.
    CAUSE_TERMS_BATCH_REFUSED: Stable cause reported when a terms-write call is refused as a whole after an earlier
      call of its job committed.
    INCIDENT_TERMS_BATCH_PREFIX: Prefix of that report's incident key, followed by the terms scope id, a colon and
      the repo-relative path of a document of the job.
    CAUSE_TERMS_LEGACY_UNSETTLED: Stable cause reported for every term line of an old terms section that a
      terms-write call leaves standing in a document of its job.
    INCIDENT_TERMS_LEGACY_PREFIX: Prefix of that report's incident key, followed by the terms scope id, a colon and
      the repo-relative path of the document the line stands in.
    CAUSE_DOMAIN_CODE_UNREADABLE: Stable cause reported while a domain tick's scan meets code files it cannot read.
    INCIDENT_DOMAIN_CODE: The one incident key that report folds under.
    CAUSE_DOMAIN_DICTIONARY_UNREADABLE: Stable cause reported while a domain tick finds the group dictionary absent
      or unreadable.
    INCIDENT_DOMAIN_DICTIONARY: The one incident key that report folds under.
    CAUSE_RELINK_NODE_UNREADABLE: Stable cause reported while a relink pass skips nodes it cannot read.
    INCIDENT_RELINK_PREFIX: Prefix of that report's incident key, followed by the scope whose nodes were skipped.
    CAUSE_RELINK_NAME_SKIPPED: Stable cause reported while a relink plan leaves out changed paths whose names are
      not valid UTF-8.
    INCIDENT_RELINK_PLAN_PREFIX: Prefix of that report's incident key, followed by the planned scope.
    CAUSE_MIRROR_FILE_UNREADABLE: Stable cause reported while a mirror sync skips files it cannot read or decode.
    INCIDENT_MIRROR_PREFIX: Prefix of that report's incident key, followed by the mirror scope.
    CAUSE_DOCTOR_MIRROR_UNREADABLE: Stable cause reported while a doctor run's mirror audit meets files or a source
      listing it cannot read.
    INCIDENT_DOCTOR_MIRROR_PREFIX: Prefix of that report's incident key, followed by the audited scope.
    CAUSE_DOCTOR_DOMAINS_FAILED: Stable cause reported while a doctor run's repo-level domain audit fails.
    INCIDENT_DOCTOR_DOMAINS: The one incident key that report folds under.
    CAUSE_LINK_FINGERPRINT_UNWRITTEN: Stable cause reported while the input fingerprint of a landed link node cannot
      be recorded.
    INCIDENT_LINK_FINGERPRINT_PREFIX: Prefix of that report's incident key, followed by the scope of the node.
    CAUSE_STRUCTURE_NAME_SKIPPED: Stable cause reported while a structure resolution leaves out tracked files whose
      names are not valid UTF-8.
    INCIDENT_STRUCTURE_NAMES: The one incident key that report folds under.
    CAUSE_TERMS_NAME_SKIPPED: Stable cause reported while a terms-write call leaves out documents of its scope whose
      names are not valid UTF-8.
    INCIDENT_TERMS_NAMES_PREFIX: Prefix of that report's incident key, followed by the terms scope id.
    CAUSE_LINK_RECALL_FAILED: Stable cause reported at info severity while a link dispatch cannot pre-compute a
      node's shortlist.
    INCIDENT_LINK_RECALL_PREFIX: Prefix of that report's incident key, followed by the scope of the node.
    CAUSE_RELINK_STATUS_UNREAD: Stable cause reported while a relink commit cannot read the working tree's status.
    INCIDENT_RELINK_STATUS: The one incident key that report folds under.
    SEVERITY_WARN: Severity wire value of a failure the work went on past.
    SEVERITY_INFO: Severity wire value of a failure the runtime still handles itself.
  """

  # Contract:
  # `lazycortex-core` is reached ONLY through its published CLI binary, NEVER by importing a core
  # Python module.

  # Expert name as it appears in `lazy.settings.json[experts]`.
  EXPERT_NAME = "wiki.curator"

  # Domain-spec writer expert name as it appears in `lazy.settings.json[experts]`.
  EXPERT_DOMAIN_WRITER = "wiki.domain-writer"

  # Tag-curator expert name as it appears in `lazy.settings.json[experts]`.
  EXPERT_TAG_CURATOR = "wiki.tag-curator"

  # Terms-curator expert name as it appears in `lazy.settings.json[experts]`.
  EXPERT_TERMS_CURATOR = "wiki.terms-curator"

  # Protocol a terms-curator job runs under, and the curate request's kind, role and review switch.
  _TERMS_PROTOCOL       = "lazycortex-wiki:lazy-wiki.terms-protocol"
  _TERMS_KIND_CURATE    = "curate"
  _PAYLOAD_ROLE         = "role"
  _TERMS_ROLE           = "terms-curator"
  _TERMS_FILES          = "files"
  _TERMS_INCLUDE_REVIEW = "include_review"

  # `settings-set` verb and the flags of a keyed write on one settings layer.
  _CMD_SETTINGS_SET = "settings-set"
  _ARG_SCOPE        = "--scope"
  _ARG_KEY          = "--key"
  _ARG_VALUE        = "--value"
  _ARG_DELETE       = "--delete"

  # `daemon-run-here` verb, its read-only action and the flag asking for its JSON verdict.
  _CMD_DAEMON_RUN_HERE = "daemon-run-here"
  _RUN_HERE_CHECK      = "check"
  _ARG_JSON            = "--json"

  # Payload `kind` value requesting a domain-spec (re)generation.
  KIND_DOMAIN_SPEC = "domain-spec"

  # Payload `kind` value requesting one surface's tag-value canon.
  KIND_NORMALIZE_TAGS = "normalize-tags"

  # Job-dir filenames the tag-curator protocol names for its context and its result.
  _CONTEXT_COLLECTED_TAGS = "collected_tags.json"
  _RESULT_ALIAS_MAP       = "alias_map.json"

  # Subcommands forwarded to lazycortex-core.
  _CMD_DISPATCH  = "dispatch-job"
  _CMD_LIST_JOBS = "list-jobs"
  _CMD_COLLECT   = "collect-job"
  _CMD_CONSUME   = "consume-job"
  _CMD_RETIRE    = "retire-jobs"
  _CMD_CANCEL    = "cancel-job"

  # `list-jobs` flags, the `{expert, job_id}` body keys `collect-job` / `consume-job` read, and the
  # `{expert, dedup_key}` body `retire-jobs` reads.
  _ARG_EXPERT    = "--expert"
  _ARG_CWD       = "--cwd"
  _JOB_EXPERT    = "expert"
  _JOB_ID        = "job_id"
  _JOB_DEDUP_KEY = "dedup_key"
  _JOB_PATH      = "path"

  # `list-jobs` flag adding each bundle's dedup key, the entry field carrying a bundle's status,
  # and the status value of a job no worker has claimed yet.
  _ARG_WITH_DEDUP_KEY = "--with-dedup-key"
  _JOB_STATUS         = "status"
  _STATUS_QUEUED      = "queued"
  # The statuses of a job that has not finished: queued, or claimed and running.
  _UNFINISHED_STATUSES = frozenset({ _STATUS_QUEUED, "active" })
  # The `cancel-job` answer field saying whether core cancelled the job.
  _JOB_CANCELLED       = "cancelled"

  # Environment variable name core reads to locate the repo.
  _ENV_REPO_ROOT = "LAZY_REPO_ROOT"

  # `error-record` verb, its flags and wire values, as the core error ledger reads them.
  _CMD_ERROR_RECORD   = "error-record"
  _ARG_KIND           = "--kind"
  _ARG_CAUSE          = "--cause"
  _ARG_INCIDENT       = "--incident"
  _ARG_SEVERITY       = "--severity"
  _ARG_DETAIL         = "--detail"
  _ARG_RESOLVE        = "--resolve"
  _KIND_PLUGIN_ERROR  = "plugin_error"

  # `error-list` verb, its state flag, and the row fields and the states of an incident still waiting for a close.
  _CMD_ERROR_LIST = "error-list"
  _ARG_STATE      = "--state"
  _STATE_ALL      = "all"
  _ROW_STATE      = "state"
  _STATES_WAITING = frozenset({ "open", "needs_operator" })
  ROW_INCIDENT    = "incident"
  ROW_CAUSE       = "cause"
  ROW_DETAIL      = "detail"

  # Field of an open-incident record: the text fragments the incident was opened over.
  _MARK_EVIDENCE = "evidence"

  # Repo-relative directory of the records of the documents a recheck gave one more curator job, and the field that
  # holds the job's dedup key. The record belongs to the document and not to an incident, because the job itself may
  # close one incident of the document and open another.
  _REQUEUED_REL   = ".runtime/lazy-wiki/terms-rechecks"
  _MARK_DEDUP_KEY = "dedup_key"

  # A dedup key no job is ever queued under, so a retire under it only proves that core answers.
  _PROBE_DEDUP_KEY = "wiki-retire-probe"

  # Severities a report may carry: `warn` for a failure the work went on past, `info` for one the runtime still
  # handles itself.
  SEVERITY_WARN = "warn"
  SEVERITY_INFO = "info"

  # Seconds one `error-record` call may take before the report is dropped.
  # limit: a fixed ceiling for every ledger call, ample for one journal append; make it a setting if a slow host
  # needs more
  _LEDGER_TIMEOUT_SEC = 10
  # Whether a ledger call of this instance ran out of its time limit; an instance starts with none.
  _timed_out = False

  # Repo-relative directory of the markers this plugin keeps for the ledger incidents it opened and has not closed,
  # so a success learns whether it has anything to close without spawning core.
  # opt: a marker exists only while the core ledger holds its incident open, which stays true because this plugin
  # is the only writer of every incident it marks; an incident closed by anyone else leaves a stale marker, which
  # the daily recheck removes, and until then it sends at most one extra, harmless resolve.
  _OPEN_INCIDENTS_REL = ".runtime/lazy-wiki/open-incidents"

  # The name of an incident's open-incident record: the first `:` of the key becomes a dot, as record names always
  # had it; every later `:`, `%` itself and the characters a file name cannot carry are percent-encoded. No key
  # prefix holds a dot, so the first dot of a name marks the first colon of its key and two keys never share a
  # record.
  _MARKER_SEPARATOR = "."
  _MARKER_UNSAFE    = str.maketrans({ "%": "%25", "/": "%2F", "\\": "%5C", ":": "%3A" })
  # A name longer than a file name may be, in UTF-8 bytes, keeps a readable prefix and ends in `%H` and the SHA-256
  # hex digest of the whole key. The encoding above writes `%` only before `25`, `2F`, `5C` or `3A`, so no name of
  # a short key holds `%H`, and two long keys share a name only when they share a digest.
  _MARKER_NAME_MAX  = 255
  _MARKER_DIGEST    = "%H"

  # Stable cause a failed retire of finished jobs reports, and the incident-key prefix it folds under,
  # followed by the expert whose jobs were not retired.
  _CAUSE_RETIRE_FAILED     = "retire-finished-failed"
  INCIDENT_RETIRE_PREFIX   = "wiki-retire:"

  # Stable cause an incident of one document carries once a second curator job left it open, so only the operator can
  # settle it.
  CAUSE_TERMS_OPERATOR_NEEDED = "terms-operator-needed"

  # Stable cause a refused terms-curator operation reports, and the incident-key prefix it folds under, followed
  # by the terms scope and the document the error concerns.
  CAUSE_TERMS_REFUSED     = "terms-operation-refused"
  INCIDENT_TERMS_PREFIX   = "wiki-terms:"

  # Stable cause a terms-write call refused as a whole after an earlier call of its job committed reports, and the
  # incident-key prefix it folds under, followed by the terms scope and the document of the job.
  CAUSE_TERMS_BATCH_REFUSED   = "terms-batch-refused"
  INCIDENT_TERMS_BATCH_PREFIX = "wiki-terms-batch:"

  # Stable cause a term line of an old terms section left standing after a terms-write call reports, and the
  # incident-key prefix it folds under, followed by the terms scope and the document the line stands in.
  CAUSE_TERMS_LEGACY_UNSETTLED = "terms-legacy-line-unsettled"
  INCIDENT_TERMS_LEGACY_PREFIX = "wiki-terms-legacy:"

  # The key of one `source` / `context` / `result` entry of a dispatch bundle that names its path, and the
  # bucket a result entry's path sits under.
  _ENTRY_PATH    = "path"
  _RESULT_BUCKET = "result"

  # Stable cause a domain tick reports while the scan meets code files it cannot read, and the one incident
  # key it folds under: the condition belongs to the repository's domain tree as a whole, not to one file.
  CAUSE_DOMAIN_CODE_UNREADABLE = "domain-code-unreadable"
  INCIDENT_DOMAIN_CODE         = "wiki-domains:unreadable-code"

  # Stable cause a domain verb reports while the group dictionary cannot be found or read, and the one incident
  # key it folds under: the dictionary belongs to the repository's domain tree as a whole.
  CAUSE_DOMAIN_DICTIONARY_UNREADABLE = "domain-dictionary-unreadable"
  INCIDENT_DOMAIN_DICTIONARY         = "wiki-domains:dictionary"

  # Stable cause a relink pass reports while it skips nodes it cannot read, and the incident-key prefix it folds
  # under, followed by the scope whose nodes were skipped.
  CAUSE_RELINK_NODE_UNREADABLE = "relink-node-unreadable"
  INCIDENT_RELINK_PREFIX       = "wiki-relink:"

  # Stable cause a relink plan reports while it leaves out changed paths whose names are not valid UTF-8, and the
  # incident-key prefix it folds under, followed by the planned scope.
  CAUSE_RELINK_NAME_SKIPPED    = "relink-name-skipped"
  INCIDENT_RELINK_PLAN_PREFIX  = "wiki-relink-plan:"

  # Stable cause a mirror sync reports while it skips files it cannot read or decode, and the incident-key prefix
  # it folds under, followed by the mirror scope.
  CAUSE_MIRROR_FILE_UNREADABLE = "mirror-file-unreadable"
  INCIDENT_MIRROR_PREFIX       = "wiki-mirror:"

  # Stable cause a doctor run reports while a scope's mirror audit meets files or a source listing it cannot read,
  # and the incident-key prefix it folds under, followed by the audited scope.
  CAUSE_DOCTOR_MIRROR_UNREADABLE = "doctor-mirror-unreadable"
  INCIDENT_DOCTOR_MIRROR_PREFIX  = "wiki-doctor-mirror:"

  # Stable cause a doctor run reports while its repo-level domain audit fails, and the one incident key it folds
  # under: the audit covers the repository's domain tree as a whole.
  CAUSE_DOCTOR_DOMAINS_FAILED = "doctor-domains-failed"
  INCIDENT_DOCTOR_DOMAINS     = "wiki-doctor:domains"

  # Stable cause a landed link node reports while its input fingerprint cannot be recorded, and the incident-key
  # prefix it folds under, followed by the scope of the node.
  CAUSE_LINK_FINGERPRINT_UNWRITTEN = "link-fingerprint-unwritten"
  INCIDENT_LINK_FINGERPRINT_PREFIX = "wiki-link-fingerprint:"

  # Stable cause a structure resolution reports while it leaves out tracked files whose names are not valid UTF-8,
  # and the one incident key it folds under: the tracked tree belongs to the repository as a whole.
  CAUSE_STRUCTURE_NAME_SKIPPED = "structure-name-skipped"
  INCIDENT_STRUCTURE_NAMES     = "wiki-structure:names"

  # Stable cause a terms-write call reports while it leaves out documents of its scope whose names are not valid
  # UTF-8, and the incident-key prefix it folds under, followed by the terms scope.
  CAUSE_TERMS_NAME_SKIPPED    = "terms-name-skipped"
  INCIDENT_TERMS_NAMES_PREFIX = "wiki-terms-names:"

  # Stable cause a link dispatch reports while the pre-computed shortlist of a node cannot be recalled, and the
  # incident-key prefix it folds under, followed by the scope of the node; the job recomputes the shortlist itself.
  CAUSE_LINK_RECALL_FAILED    = "link-recall-failed"
  INCIDENT_LINK_RECALL_PREFIX = "wiki-link-recall:"

  # Stable cause a relink commit reports while the working tree's status cannot be read to list the wiki files
  # changed outside the run, and the one incident key it folds under: the status belongs to the whole checkout.
  CAUSE_RELINK_STATUS_UNREAD = "relink-status-unread"
  INCIDENT_RELINK_STATUS     = "wiki-relink-commit:unledgered"

  # Valid kind values that the curator protocol recognises. Callers place one
  # of these as the payload's `kind` field; the payload is written verbatim to
  # `request.json` by core, so the curator reads `request.json["kind"]`.
  KIND_CLASSIFY = "classify"
  KIND_LINK     = "link"

  # Payload field naming the curation kind, which also scopes the dedup key.
  _PAYLOAD_KIND = "kind"

  # Payload fields of a batch job: the scope, the node list, and each node's own path, pins, shortlist and
  # link-input fingerprint.
  _PAYLOAD_SCOPE_ID         = "scope_id"
  _PAYLOAD_NODES            = "nodes"
  _PAYLOAD_NODE_PATH        = "node_path"
  _PAYLOAD_PINS             = "pins"
  _PAYLOAD_CANDIDATES       = "candidates"
  _PAYLOAD_LINK_FINGERPRINT = "link_fingerprint"

  # Bundle fields of a batch job: the caller-minted id and the links to the job's input.
  _BUNDLE_JOB_ID = "job_id"
  _BUNDLE_SOURCE = "source"
  # Keys of one link: its path, the command whose output the runtime writes there, and the two marks of a node file.
  _LINK_PATH     = "path"
  _LINK_COMMAND  = "command"
  _LINK_EMBED    = "embed"
  _LINK_OPTIONAL = "optional"
  # The command that prints a part of the computed input, and its arguments.
  _BRIEF_COMMAND    = ( "lazycortex-wiki", "curation-brief" )
  _ARG_BRIEF_JOB_ID = "--job-id"
  _ARG_BRIEF_REPO   = "--repo"
  _ARG_BRIEF_NODE   = "--node"
  # Job-dir files the computed parts are written to: the shared part, and one chunk per node by its position.
  _BRIEF_SHARED_FILE = "source/curation-brief.md"
  _BRIEF_NODE_FILE   = "source/curation-node-{:03d}.md"
  # How the runtime prints the request it gives the expert as text; a batch is measured in the same form.
  _REQUEST_INDENT = 2
  # How the runtime frames a text it gives the expert: the blank line ahead of a block, its header line, the least
  # fence, and what the header calls the request and an input of the job.
  _BLOCK_GAP           = "\n\n"
  _BLOCK_HEADER        = "Embedded {} — {}"
  _BLOCK_MIN_FENCE     = 3
  _BLOCK_FENCE_RUN     = re.compile("`+")
  _BLOCK_REQUEST_FILE  = "request.json"
  _BLOCK_LABEL_REQUEST = "request.json"
  _BLOCK_LABEL_SOURCE  = "source input"
  # Hex digits of a job id this plugin mints, the length core mints its own with.
  _JOB_ID_LENGTH = 12

  # The oldest core that delivers a job's input from the links of its request, and where its version is read: the
  # manifest under the core root, two levels above the resolved `bin/lazycortex-core`.
  _CORE_LINKS_MIN       = ( 15, 0, 0 )
  _CORE_MANIFEST_REL    = ".claude-plugin/plugin.json"
  _CORE_VERSION_KEY     = "version"
  _MSG_CORE_UNSUPPORTED = "lazycortex-core >= 15.0.0 is required to queue curator batch jobs (input links)"
  # The verdict of the core version check: `None` until this instance first checks, then `""` for a core that
  # delivers input links and the refusal text otherwise.
  # opt: core cannot change under a running dispatcher — the binary is resolved once per instance — so the
  # manifest is read once per instance rather than once per batch.
  _core_refusal: str | None = None

  # Settings that override the batch limits: `wiki.curator_batch.<kind>.max_input_chars` / `.max_nodes`.
  _CFG_CURATOR_BATCH   = "curator_batch"
  _CFG_MAX_INPUT_CHARS = "max_input_chars"
  _CFG_MAX_NODES       = "max_nodes"
  _CFG_BATCH_PREFIX    = "wiki.curator_batch"

  # The limits each kind is cut by when the settings name none: the size of one job's brief in characters, then
  # the number of nodes in one job.
  _BATCH_DEFAULTS = {
    KIND_LINK:     ( 227_000, 100 ),
    KIND_CLASSIFY: ( 200_000, 1 ),
  }

  # Payload field carrying the classify anchor, and the keys of its entries.
  _PAYLOAD_EXISTING_TAGS = "existing_tags"
  _ANCHOR_VALUE          = "value"
  _ANCHOR_COUNT          = "count"
  _ANCHOR_EXAMPLES       = "examples"

  def __init__(self, *, repo: Path) -> None:
    """
    Resolve the `lazycortex-core` CLI binary on construction.

    Args:
      repo: Repository root the dispatcher works for; the core plugin is looked up for it.

    Raises:
      RuntimeError: When no lookup stage finds a usable `lazycortex-core` binary.
    """
    self._cli = _axes.resolve_core_cli(repo)

  # ------------------------------------------------------------------
  @property
  def has_timed_out(self) -> bool:
    """
    Whether a ledger call of this dispatcher ran out of its time limit.

    Notes:
      - Becomes `True` once a ledger call of this instance, `report_open` or `close_open_incident` reaching core's
        `error-record`, ran out of its time limit, and stays `True` afterwards.
      - A call that core refused or that could not be delivered is no timeout.
      - Read-only.
    """
    return self._timed_out

  # ------------------------------------------------------------------
  def dispatch_curator(self, *,
                       repo: Path,
                       node_path: Path,
                       payload: dict) -> dict:
    """
    Queue a `wiki.curator` job for one node via `dispatch-job`, as a batch of that one node.

    Serves callers that curate a single node through the same queueing as a batch.

    Guarantees:
      - The job is queued exactly as `dispatch_curator_batch` queues a batch of the one node: the payload's node
        path, pins, shortlist and link-input fingerprint make up the node, and every other field except `kind` and
        `scope_id` is shared by the batch.
      - A node lying outside the repository is refused with a `RuntimeError` before anything is queued, so no job
        exists for it afterwards.

    Args:
      repo: Absolute path to the repository root.
      node_path: Absolute or repo-relative path to the node being curated.
      payload: Caller-assembled curation payload dict (scope id, node path, pins, and the fields of its kind). The
        caller MUST carry the curation `kind` (`classify` / `link`) in `payload["kind"]`; the method never supplies
        it.

    Returns:
      Parsed JSON response from `dispatch-job`, typically `{"job_id": "<id>", "queue_path": "<abs-path>"}`.

    Raises:
      RuntimeError: When the node lies outside the repository or the job could not be queued, among others because
        `lazycortex-core` is older than 15.0.0 or its version cannot be read; the message says why.
      ValueError: When a `wiki.curator_batch` setting is malformed, or `payload["kind"]` is neither `link` nor
        `classify`.
    """

    # Contract:
    # A one-node dispatch is queued exactly as a batch of that one node: the payload's node path, pins, shortlist
    # and link-input fingerprint make up the node, and every other field except `kind` and `scope_id` is shared by
    # the batch.

    # Contract:
    # A node lying outside the repository is refused with a `RuntimeError` before anything is queued, so no job
    # exists for it afterwards.

    # the node's own fields make up the one item; everything else but the batch's name is shared
    item = { self._PAYLOAD_NODE_PATH: str(node_path), self._PAYLOAD_PINS: payload.get(self._PAYLOAD_PINS) }
    for key in ( self._PAYLOAD_CANDIDATES, self._PAYLOAD_LINK_FINGERPRINT ):
      if key in payload:
        item[key] = payload[key]
    own = { self._PAYLOAD_KIND, self._PAYLOAD_SCOPE_ID, self._PAYLOAD_NODE_PATH, self._PAYLOAD_PINS,
            self._PAYLOAD_CANDIDATES, self._PAYLOAD_LINK_FINGERPRINT }
    outcome = self.dispatch_curator_batch(
      repo = repo, kind = str(payload.get(self._PAYLOAD_KIND, "")),
      scope_id = str(payload.get(self._PAYLOAD_SCOPE_ID, "")), items = [ item ],
      shared = { key: value for key, value in payload.items() if key not in own },
    )[0]

    # guard: the one job could not be queued, and the caller learns why
    if outcome.answer is None:
      raise RuntimeError(outcome.error)
    return outcome.answer

  # ------------------------------------------------------------------
  def dispatch_curator_batch(self, *,
                             repo: Path,
                             kind: str,
                             scope_id: str,
                             items: list[dict],
                             shared: dict) -> list[CuratorBatchOutcome]:
    """
    Queue `wiki.curator` jobs for a batch of nodes of one scope and one kind, cut by the kind's batch limits.

    Each job carries its nodes in `request.json["nodes"]` and names each node file as an optional link, so a node
    removed before the job is claimed is skipped rather than failing the job. The expert receives the job's input
    as links: the part every node shares, then for each node its computed part followed by the node file's text.

    Guarantees:
      - Every kind is batched by two limits, the size of a job's input and the number of nodes in a job, each with
        a built-in value; by default a classify item is a job of its own, while link items share jobs.
      - `wiki.curator_batch.<kind>.max_input_chars` and `.max_nodes` each override one limit of that kind
        independently; an absent key keeps the built-in limit.
      - Items keep their order and a job takes items while its input — the request text, the computed shared part
        once, and for each node its request entry, its computed part and the text of its file — stays within the
        size limit and its node count within the node limit; an item that alone exceeds the size limit is queued
        alone.
      - A job's `dedup_key` is the list of `curator_dedup_key` of exactly its nodes.
      - Before a job is queued, the finished jobs holding any of its keys are retired, so an earlier finished job
        never absorbs it while a waiting or running one still does; a retire that fails never stops the dispatch.
      - A job whose dispatch fails is reported in its outcome and never stops the jobs after it. Measuring the batch
        against the size limit happens before any job is queued, and a failure there raises instead.
      - A malformed batch setting, or a `kind` other than `link` or `classify`, raises a `ValueError` before
        anything is queued, so no job of the batch exists afterwards.
      - A `lazycortex-core` older than 15.0.0, or one whose version cannot be read or parsed, queues nothing: no
        job is retired and none is dispatched, and the single outcome returned covers every item with an error
        naming `lazycortex-core >= 15.0.0`.

    Args:
      repo: Absolute path to the repository root.
      kind: The curation kind, `classify` or `link`.
      scope_id: The scope every item belongs to.
      items: One `{node_path, pins, candidates?}` entry per node; `node_path` absolute or repo-relative.
      shared: The fields every node of the batch shares: `tag_axes` and `existing_tags` for classify,
        `topics_path` for link.

    Returns:
      One outcome per job, in order, naming its nodes and core's answer or the failure. An unsupported
      `lazycortex-core` gives a single outcome naming every item's node path, with no answer and the refusal as
      its error.

    Raises:
      ValueError: When a `wiki.curator_batch` setting is malformed, or `kind` is neither `link` nor `classify`; the
        message names the key or the kind.
      RuntimeError: When the batch holds two or more items, the kind's node limit is above one and the language
        cannot be resolved through the core CLI, so the batch cannot be measured.
      OSError: When the batch holds two or more items, the kind's node limit is above one and a node on disk or the
        catalog cannot be read while measuring the batch.
      UnicodeError: When the batch holds two or more items, the kind's node limit is above one and a node or the
        catalog is not valid UTF-8.
    """

    # Contract:
    # Every kind of curation is batched by two limits, each with a built-in value: the size of a job's brief and
    # the number of nodes in a job. By default a classify item is a job of its own, while link items share jobs.
    # `wiki.curator_batch.<kind>.max_input_chars` and `.max_nodes` each override one limit of that kind
    # independently; an absent key keeps the built-in limit.

    # Contract:
    # A job's brief — the shared part once plus each node's chunk — stays within the size limit unless the job
    # holds a single item, and its node count stays within the node limit. Item order is kept across the jobs.

    # Contract:
    # A job's `dedup_key` is the list of `curator_dedup_key` of exactly its nodes, so a node already waiting in
    # any job is recognised by its own key. A failed job is reported in its outcome and never stops the next.

    # Contract:
    # Before a job is queued, the finished jobs holding any of its node keys are retired, so an earlier finished
    # job never absorbs the new one, while a waiting or running job still does. A retire that fails never stops
    # the dispatch.

    # Contract:
    # A malformed `wiki.curator_batch` setting, or a `kind` that is neither `link` nor `classify`, raises a
    # `ValueError` before anything is queued, so no job of the batch exists afterwards.

    # Contract:
    # On a `lazycortex-core` older than 15.0.0, or one whose version cannot be read or parsed, nothing is queued:
    # no finished job is retired and no job is dispatched. A single outcome covers every item and carries an
    # error naming `lazycortex-core >= 15.0.0`.

    # Domain(runtime.jobs):
    # # Batching curation jobs by the size of their input
    # Nodes of one scope and one kind of curation are always curated in batches, so the fixed price of a job is
    # paid once for several nodes; there is one mode and no switch to turn it off. A job's size is bounded in two
    # ways: by the length of the input its expert reads, which is the part every node shares, counted once, plus
    # each node's own part, and by the number of nodes. Nodes differ in weight by tens of times, so a count of
    # nodes alone would bound nothing; the length of the input is the main bound and the count is only a second
    # guard on the length of the answer. Every kind of curation has both bounds of its own, and each bound has a
    # built-in value. Linking allows 227 000 characters of input and 100 nodes per job. Classification allows
    # one node per job and 200 000 characters of input, a bound of its own and not linking's, which matters only
    # once the count is raised: while a kind's count bound is one node, its jobs are not measured at all, and
    # every node goes straight into a job of its own. The defaults differ because a classification decided
    # together with other nodes loses topics and connectors, and its application outlasts the time of the job,
    # so by default it is decided one node at a time; a linking batch keeps the fixed price of a job shared, at
    # the accepted cost of somewhat fewer links per node than a job of one node gives. A repository's settings
    # may override either bound of either kind, each one separately; a bound the settings leave out keeps its
    # built-in value. Nodes keep their order across the jobs, and a node too large for any job still gets a job
    # of its own.

    max_chars, max_nodes = self._read_batch_limits(repo, kind)

    # guard: a core that does not deliver input links would run every job without its input, so nothing is queued
    if refusal := self._read_core_links_refusal():
      paths = [ str(item.get(self._PAYLOAD_NODE_PATH, "")) for item in items ]
      return [ CuratorBatchOutcome(node_paths = paths, answer = None, error = refusal) ]

    # a classify batch anchors to the dictionary once, and every job of the batch carries the same anchor
    merged = self._merge_dictionary_anchor(repo, { self._PAYLOAD_KIND: kind, **shared })
    merged = { key: value for key, value in merged.items() if key != self._PAYLOAD_KIND }

    # each chunk becomes one job; a failed one is reported and the next still goes out
    outcomes: list[CuratorBatchOutcome] = []
    for chunk in self._split_batch(repo, kind, scope_id, items, merged, max_chars = max_chars,
                                   max_nodes = max_nodes):
      paths = [ str(item.get(self._PAYLOAD_NODE_PATH, "")) for item in chunk ]
      try:
        answer = self._dispatch_chunk(repo, kind, scope_id, chunk, merged)
      except (RuntimeError, ValueError, OSError) as error:
        outcomes.append(CuratorBatchOutcome(node_paths = paths, answer = None, error = str(error)))
        continue
      outcomes.append(CuratorBatchOutcome(node_paths = paths, answer = answer, error = None))
    return outcomes

  # ------------------------------------------------------------------
  def _read_core_links_refusal(self) -> str:
    """
    Check that the `lazycortex-core` this instance calls delivers a job's input from the links of its request.

    Notes:
      - Reads the core plugin manifest beside the resolved core binary on the first call only; the verdict is
        remembered for the lifetime of the instance.
      - An unreadable manifest and an unparsable or malformed version count as an unsupported core.

    Returns:
      An empty string when the core is `lazycortex-core >= 15.0.0`; otherwise the refusal text, which names
      `lazycortex-core >= 15.0.0` and the version or manifest problem found.
    """

    # a verdict reached once is remembered for the lifetime of the instance
    if self._core_refusal is not None:
      return self._core_refusal

    # the manifest sits under the core root, two levels above the resolved binary
    manifest = self._cli.parent.parent / self._CORE_MANIFEST_REL

    # an unreadable manifest or an unparsable version proves nothing, so it refuses like an old core
    try:
      version = json.loads(manifest.read_text(encoding = _ENCODING)).get(self._CORE_VERSION_KEY)
      found = tuple(int(part) for part in version.split("."))
    except (OSError, ValueError, AttributeError) as error:
      self._core_refusal = f"{self._MSG_CORE_UNSUPPORTED}; cannot read the core version from {manifest}: {error}"
      return self._core_refusal

    # guard: a version without three numeric parts, or one older than the minimum, refuses
    if len(found) != len(self._CORE_LINKS_MIN) or found < self._CORE_LINKS_MIN:
      self._core_refusal = f"{self._MSG_CORE_UNSUPPORTED}; found {version!r} in {manifest}"
      return self._core_refusal
    self._core_refusal = ""
    return self._core_refusal

  # ------------------------------------------------------------------
  def _read_batch_limits(self, repo: Path, kind: str) -> tuple[int, int]:
    """
    Read the batch limits of one curation kind: its built-in limits, each overridden by the repository's settings.

    Args:
      repo: Absolute path to the repository root.
      kind: The curation kind whose limits are read, `link` or `classify`.

    Returns:
      The `(max_input_chars, max_nodes)` pair; each is the kind's settings value when its key is present and not
      `null`, and the kind's built-in limit otherwise.

    Raises:
      ValueError: When `kind` is neither `link` nor `classify`, when `curator_batch` or a kind entry is not an
        object, when a kind key is neither `link` nor `classify`, or when a limit is not a positive integer; the
        message names the key.
    """
    # guard: only the two curation kinds have limits to cut by
    if kind not in self._BATCH_DEFAULTS:
      raise ValueError(f"unknown curation kind {kind!r}, expected {self.KIND_LINK} or {self.KIND_CLASSIFY}")

    # an absent section overrides nothing
    section = _scope.ScopeResolver(repo = repo).load_wiki().get(self._CFG_CURATOR_BATCH)
    if section is None:
      section = {}

    # guard: the section must map kinds to their limits
    if not isinstance(section, dict):
      raise ValueError(f"{self._CFG_BATCH_PREFIX} must be an object, got {section!r}")

    # every kind entry is checked, so a typo in one is reported even when the other kind is dispatched
    for entry_kind, entry in section.items():
      key = f"{self._CFG_BATCH_PREFIX}.{entry_kind}"
      # guard: only the two curation kinds take limits
      if entry_kind not in ( self.KIND_LINK, self.KIND_CLASSIFY ):
        raise ValueError(f"{key}: unknown curation kind, expected {self.KIND_LINK} or {self.KIND_CLASSIFY}")
      # guard: a kind entry maps limit names to values
      if not isinstance(entry, dict):
        raise ValueError(f"{key} must be an object, got {entry!r}")
      for name in ( self._CFG_MAX_INPUT_CHARS, self._CFG_MAX_NODES ):
        value = entry.get(name)
        # guard: a present limit must be a positive integer, never a bool, a float or text
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
          raise ValueError(f"{key}.{name} must be a positive integer, got {value!r}")

    # each limit is the kind's own setting when one is given, and the kind's built-in limit otherwise; a null
    # setting gives none
    entry = section.get(kind) or {}
    max_chars, max_nodes = entry.get(self._CFG_MAX_INPUT_CHARS), entry.get(self._CFG_MAX_NODES)
    default_chars, default_nodes = self._BATCH_DEFAULTS[kind]
    return ( default_chars if max_chars is None else max_chars, default_nodes if max_nodes is None else max_nodes )

  # ------------------------------------------------------------------
  def _split_batch(self,
                   repo: Path,
                   kind: str,
                   scope_id: str,
                   items: list[dict],
                   shared: dict,
                   *,
                   max_chars: int,
                   max_nodes: int) -> list[list[dict]]:
    """
    Cut a batch's items into the chunks that become its jobs.

    Items keep their order across the chunks. A batch of one item, or one whose node limit is one, is not measured:
    every item is a chunk of its own. A chunk is measured by the text its job's expert receives: the request, the
    computed parts and the text of the node files.

    Args:
      repo: Absolute path to the repository root.
      kind: The curation kind.
      scope_id: The scope of the items.
      items: The batch's items, in order.
      shared: The fields the batch's nodes share, anchor merged.
      max_chars: The size limit of one job's input text, in characters.
      max_nodes: The node-count limit of one job.

    Returns:
      The chunks, in item order.

    Raises:
      RuntimeError: When the batch holds two or more items, the node limit is above one and the language cannot be
        resolved through the core CLI.
      OSError: When the batch holds two or more items, the node limit is above one and a node on disk or the
        catalog cannot be read.
      UnicodeError: When the batch holds two or more items, the node limit is above one and a node or the catalog
        is not valid UTF-8.
    """
    # guard: with nothing to group, or with one node per job at most, every item is its own job unmeasured
    if len(items) <= 1 or max_nodes <= 1:
      return [ [ item ] for item in items ]

    # the computed parts are built by the code that prints them at claim, from the tree as it stands now
    head = { self._PAYLOAD_KIND: kind, self._PAYLOAD_SCOPE_ID: scope_id, **shared }
    parts = _curation_brief.CurationBrief(repo = repo, request = { **head, self._PAYLOAD_NODES: items }).build()

    # Decision: a job is measured by everything its expert is shown for the batch, not by the texts alone — the
    # request, the shared computed part, each node's computed chunk and each node file all reach the expert as
    # blocks, so the limit bounds the blocks whole, frames and line breaks included. The request is measured as the
    # one text the job carries, with its nodes as they are queued, so nothing of it is estimated.

    # what every job of the batch carries once besides its request: the shared computed part, as it is printed
    fixed = self._measure_block(self._BLOCK_LABEL_SOURCE, self._BRIEF_SHARED_FILE, parts.shared + _NL)

    # items join the current chunk while what the job shows stays within both limits, and a lone oversized item
    # still gets a job of its own
    chunks: list[list[dict]] = []
    current: list[dict] = []
    entries: list[dict] = []
    size = fixed
    for item, node in zip(items, parts.nodes, strict = True):
      abs_node = self._resolve_node(repo, Path(item.get(self._PAYLOAD_NODE_PATH, "")))
      entry = { **item, self._PAYLOAD_NODE_PATH: str(abs_node) }

      # the node's own blocks are measured at the place it would take in the current chunk, then in a new one
      weight = self._measure_node(repo, entry, node.text, len(current) + 1)
      shown = size + weight + self._measure_request(head, [ *entries, entry ])
      if current and (shown > max_chars or len(current) >= max_nodes):
        chunks.append(current)
        current, entries, size = [], [], fixed
        weight = self._measure_node(repo, entry, node.text, 1)
      current.append(item)
      entries.append(entry)
      size += weight

    # the last chunk is never empty: the loop ran at least twice
    chunks.append(current)
    return chunks

  # ------------------------------------------------------------------
  def _measure_request(self, head: dict, entries: list[dict]) -> int:
    """
    Measure the block a job's request is shown in.

    Args:
      head: The request without its nodes.
      entries: The request's nodes, as they are queued.

    Returns:
      The length in characters of the request's block.
    """
    # the runtime prints the request as indented JSON ending with a line break
    text = self._to_request_text({ **head, self._PAYLOAD_NODES: entries }) + _NL
    return self._measure_block(self._BLOCK_LABEL_REQUEST, self._BLOCK_REQUEST_FILE, text)

  # ------------------------------------------------------------------
  def _measure_node(self, repo: Path, entry: dict, chunk: str, position: int) -> int:
    """
    Measure the blocks one node adds to a job besides its request entry.

    Args:
      repo: Absolute path to the repository root.
      entry: The node's request entry, its path absolute.
      chunk: The node's computed chunk.
      position: The node's place in its job, counted from one.

    Returns:
      The length in characters of the node's computed block plus, for a node on disk, the block of its file.

    Raises:
      OSError: When the node file exists and cannot be read.
      UnicodeError: When the node file is not valid UTF-8.
    """
    # the computed chunk is printed with a line break into the file named by the node's place
    size = self._measure_block(self._BLOCK_LABEL_SOURCE, self._BRIEF_NODE_FILE.format(position), chunk + _NL)

    # guard: a node that is not on disk is an optional link the runtime skips, so it has no block
    node_path = Path(entry[self._PAYLOAD_NODE_PATH])
    if not node_path.is_file():
      return size

    # the node file is shown as it stands, under its repo-relative path
    text = node_path.read_bytes().decode(_ENCODING)
    return size + self._measure_block(self._BLOCK_LABEL_SOURCE, _curation_brief.to_repo_rel(repo, node_path), text)

  # ------------------------------------------------------------------
  @classmethod
  def _measure_block(cls, label: str, path: str, text: str) -> int:
    """
    Measure a text as the runtime shows it to the expert: in a block of its own.

    Args:
      label: The kind word the block's header names the file by.
      path: The path the block's header names.
      text: The text the block holds.

    Returns:
      The length in characters of the block, the blank line ahead of it included.
    """

    # Decision: the frame is counted here exactly, in one place, not bounded from above and not left out — it
    # mirrors `_format_embedded_block` and the blank line `_compose_user_prompt` puts ahead of each block in core's
    # `expert_pump.py`, which names a file of the job directory by its path inside that directory, so nothing in a
    # frame depends on where the runtime keeps a job. A change of the core's frame is a change here.

    # the fence outgrows every run of backticks in the text, and never falls below the least fence
    longest = max(( len(run) for run in cls._BLOCK_FENCE_RUN.findall(text) ), default = 0)
    fence = max(cls._BLOCK_MIN_FENCE, longest + 1)

    # the blank line, the header line, the opening fence line, the text ending its last line, the closing fence
    header = cls._BLOCK_HEADER.format(label, path)
    closing = fence if text.endswith(_NL) else fence + len(_NL)
    return len(cls._BLOCK_GAP) + len(header) + len(_NL) + fence + len(_NL) + len(text) + closing

  # ------------------------------------------------------------------
  @classmethod
  def _to_request_text(cls, value: dict) -> str:
    """
    Render a part of a request as the JSON text the runtime gives the expert.

    Args:
      value: The request, or one entry of it.

    Returns:
      The JSON text of the value.
    """
    return json.dumps(value, indent = cls._REQUEST_INDENT, ensure_ascii = False)

  # ------------------------------------------------------------------
  def _dispatch_chunk(self, repo: Path, kind: str, scope_id: str, chunk: list[dict], shared: dict) -> dict:
    """
    Queue one job for a chunk of a batch.

    The job's input is a list of source links: one computed link for the part the nodes share, then for each node a
    computed link and the node file as an optional link embedded in the expert's first message, so a node removed
    before the job is claimed is skipped.

    Notes:
      - Retires the finished jobs holding any of the chunk's dedup keys before the job is queued.

    Args:
      repo: Absolute path to the repository root.
      kind: The curation kind.
      scope_id: The scope of the chunk's nodes.
      chunk: The chunk's items.
      shared: The fields the batch's nodes share, anchor merged.

    Returns:
      Core's answer to the dispatch.

    Raises:
      RuntimeError: When a node lies outside the repository, or core refuses the dispatch.
      ValueError: When core answers with text that is not JSON.
    """
    # every node is named by its absolute path; one outside the repository has no place in a job
    nodes = []
    for item in chunk:
      abs_node = self._resolve_node(repo, Path(item.get(self._PAYLOAD_NODE_PATH, "")))
      # guard: a node outside the repository is refused before anything is queued
      if not abs_node.is_relative_to(Path(repo).resolve()):
        raise RuntimeError(f"node {abs_node} lies outside the repository at {repo}")
      nodes.append({ **item, self._PAYLOAD_NODE_PATH: str(abs_node) })

    # Decision: each node file is an optional link, not a required one — the pump fails a whole job when one
    # required input is missing at claim, and a node removed meanwhile must only be skipped

    # Decision: a node's computed chunk is a link of its own, standing right before the node file, not one file
    # with the chunks of all nodes — the runtime embeds links in the order the job names them, so this keeps a
    # node's candidates next to its text, the layout batch quality was measured on. The price is one command run
    # per node when the job is claimed.

    # Domain(runtime.jobs):
    # # Collapsing repeated requests in the queue
    # A request for expert work carries a deduplication key: a repeat is absorbed by any request under the same
    # key that is still active — waiting, running, or finished but not yet collected by its caller. Before
    # dispatching, the caller tries to release its finished requests under the key, so an earlier finished
    # request normally does not block a new one, while a waiting or running one absorbs the repeat. When the
    # release fails, the ask still goes out and the old finished request absorbs it. The key is built from the
    # kind of work and the target it applies to, so different kinds of work on one target stay independent
    # requests. Were the kind of work left out of the key, an already-finished but not yet collected request
    # would swallow the request of another kind that it spawned itself. The target is reduced to one canonical
    # written form, otherwise the same target named two ways yields two keys and two requests instead of one.
    # A request that covers several targets at once carries one key per target, and holds every one of them.
    # Each target is therefore recognised by its own key whether it waits alone or inside a larger request, and
    # each key is released separately before the ask. Such a request is absorbed only when every key it names is
    # already held, by one request or by several; when only some are held, it is queued anew.

    # the job id is minted here so the brief command can name the job it prints the input of
    job_id = uuid.uuid4().hex[ : self._JOB_ID_LENGTH]
    command = [ *self._BRIEF_COMMAND, self._ARG_BRIEF_JOB_ID, job_id, self._ARG_BRIEF_REPO, str(repo) ]

    # the shared computed part leads; then each node's computed chunk and, right after it, the node file itself
    source: list[dict] = [ { self._LINK_PATH: self._BRIEF_SHARED_FILE, self._LINK_COMMAND: command } ]
    for position, node in enumerate(nodes, start = 1):
      rel = _curation_brief.to_repo_rel(repo, node[self._PAYLOAD_NODE_PATH])
      source.extend([
        { self._LINK_PATH: self._BRIEF_NODE_FILE.format(position),
          self._LINK_COMMAND: [ *command, self._ARG_BRIEF_NODE, rel ] },
        { self._LINK_PATH: rel, self._LINK_EMBED: True, self._LINK_OPTIONAL: True },
      ])
    bundle: dict = {
      "expert":    self.EXPERT_NAME,
      "payload":   { self._PAYLOAD_KIND: kind, self._PAYLOAD_SCOPE_ID: scope_id, self._PAYLOAD_NODES: nodes, **shared },
      self._BUNDLE_SOURCE: source,
      "result":    self._build_result_entries([ "curation.json" ]),
      "dedup_key": [ self.curator_dedup_key(repo = repo, node_path = Path(node[self._PAYLOAD_NODE_PATH]), kind = kind)
                     for node in nodes ],
      self._BUNDLE_JOB_ID: job_id,
    }
    self._retire_finished(repo, bundle)
    return self._call_core(self._CMD_DISPATCH, bundle, repo)

  # ------------------------------------------------------------------
  @classmethod
  def curator_dedup_key(cls, *, repo: Path, node_path: Path, kind: str) -> str:
    """
    Return the dedup key a curator job of one kind for one node is queued under.

    Guarantees:
      - The key is the entry that the job holding the node carries in its `dedup_key` list, for jobs queued
        by `dispatch_curator` and by `dispatch_curator_batch` alike.
      - Relative and absolute spellings of one node give the same key.

    Args:
      repo: Absolute path to the repository root.
      node_path: Absolute or repo-relative path to the node.
      kind: The curation kind, one of the `KIND_*` values.

    Returns:
      The key a queued job holding that node carries in its `dedup_key` list for that kind; relative
      and absolute spellings of one node give the same key.
    """

    # Contract:
    # The returned key is the entry that the job holding the node carries in its `dedup_key` list,
    # whether the job came from `dispatch_curator` or from `dispatch_curator_batch`. A relative and an
    # absolute spelling of one node give the same key. Callers match this key against the queue to
    # recognise a node whose job already waits there.

    # the kind and the resolved absolute node path make up the key
    return f"{kind}:{cls._resolve_node(repo, node_path)}"

  # ------------------------------------------------------------------
  @staticmethod
  def _resolve_node(repo: Path, node_path: Path) -> Path:
    """
    Resolve a node path to its absolute form.

    Args:
      repo: Absolute path to the repository root.
      node_path: Absolute or repo-relative path to the node.

    Returns:
      The resolved absolute path; a relative path resolves against `repo`.
    """
    return node_path.resolve() if node_path.is_absolute() else (Path(repo) / node_path).resolve()

  # ------------------------------------------------------------------
  def query_queued_dedup_keys(self, *, repo: Path, expert: str) -> set[str]:
    """
    Return the dedup keys of one expert's jobs that wait unclaimed, via `list-jobs`.

    Guarantees:
      - The returned set holds only the keys of jobs no worker has claimed yet (status `queued`); the key
        of a running job is never returned.
      - A queued job that holds several keys contributes every one of them.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose queue is read.

    Returns:
      The keys of the jobs no worker has claimed yet; a running job is left out, and a batch job contributes every
      key it holds. Empty when core answered with anything but a JSON array.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """

    # Contract:
    # The returned set holds only the keys of jobs no worker has claimed yet (status `queued`); the key of
    # a running job is NEVER returned. Callers skip a dispatch on a hit, which is safe only for an
    # unclaimed job, because it will still read its source as it stands when claimed. A running job may
    # have read the source before its latest change, so its node must still be dispatched.

    # Contract:
    # A queued job that holds several keys contributes every one of them, so a node queued inside a batch job is
    # recognised by its own key.

    # only a job nobody claimed yet will still read its source as it stands when it is claimed
    return self._query_dedup_keys(repo, expert, frozenset({ self._STATUS_QUEUED }))

  # ------------------------------------------------------------------
  def query_unfinished_dedup_keys(self, *, repo: Path, expert: str) -> set[str]:
    """
    Return the dedup keys of one expert's jobs that have not finished, queued and running alike.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose queue is read.

    Returns:
      The keys of the unfinished jobs, a batch job contributing every key it holds. Empty when core answered with
      anything but a JSON array.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    return self._query_dedup_keys(repo, expert, self._UNFINISHED_STATUSES)

  # ------------------------------------------------------------------
  def _query_dedup_keys(self, repo: Path, expert: str, statuses: frozenset[str]) -> set[str]:
    """
    Return the dedup keys of one expert's jobs in any of the given statuses.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose queue is read.
      statuses: Job statuses that count.

    Returns:
      Every key held by a job in one of the statuses; empty when core answered with anything but a JSON array.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    listing = self._run_core(
      [ self._CMD_LIST_JOBS, self._ARG_EXPERT, expert, self._ARG_WITH_DEDUP_KEY, self._ARG_CWD, str(repo) ],
      {}, repo,
    )

    # guard: core answered with something that is not a listing
    if not isinstance(listing, list):
      return set()

    # the keys of every job in a wanted status
    keys: set[str] = set()
    for entry in listing:
      # guard: an entry that is not an object names no job
      if not isinstance(entry, dict):
        continue

      # a job in any other status is left out
      if entry.get(self._JOB_STATUS) not in statuses:
        continue

      # a batch job holds every key of its list, a one-node job its one string
      held = entry.get(self._JOB_DEDUP_KEY)
      keys.update(key for key in ( held if isinstance(held, list) else [ held ] ) if isinstance(key, str))
    return keys

  # ------------------------------------------------------------------
  def cancel_scope_jobs(self, *, repo: Path, scope_id: str) -> list[str]:
    """
    Cancel every curator job of one scope that has not finished yet.

    Guarantees:
      - Every curator job that is queued or active and whose request names the scope is cancelled through core.
        Jobs of other scopes, finished jobs, and jobs whose request cannot be read or names no scope are never
        cancelled.
      - The returned ids are those of the cancelled jobs, in the order core lists them.

    Notes:
      - Each cancellation is a separate call to core; when one fails, the jobs cancelled before it stay cancelled.

    Args:
      repo: Absolute path to the repository root.
      scope_id: The scope whose jobs are cancelled.

    Returns:
      The ids of the cancelled jobs, in the order core lists them.

    Raises:
      RuntimeError: When a core subprocess exits non-zero.
      json.JSONDecodeError: When a core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When a core subprocess stdout is not valid UTF-8 text.
    """

    # Contract:
    # Every curator job that is queued or active and whose request names the scope is cancelled through core. Jobs
    # of other scopes, finished jobs, and jobs whose request cannot be read or names no scope are NEVER cancelled.

    # Contract:
    # The returned ids are those of the cancelled jobs, in the order core lists them.

    # Domain(wiki.scope):
    # # A removed scope takes its waiting curation with it
    # Removing a scope means the wiki stops touching its documents. Curation already waiting in the queue for
    # that scope, or running at that moment, is called off, so nothing is written into documents that no scope
    # covers any more. Curation of the other scopes, and curation that has already finished, stays as it is.

    listing = self._run_core([ self._CMD_LIST_JOBS, self._ARG_EXPERT, self.EXPERT_NAME, self._ARG_CWD, str(repo) ],
                             {}, repo)

    # the scope's unfinished jobs: core lists each with its id, its directory and its status
    targets = [
      entry[self._JOB_ID]
      for entry in ( listing if isinstance(listing, list) else [] )
      if isinstance(entry, dict) and entry.get(self._JOB_STATUS) in self._UNFINISHED_STATUSES
      and isinstance(entry.get(self._JOB_ID), str) and isinstance(entry.get(self._JOB_PATH), str)
      and self._read_request_scope(Path(entry[self._JOB_PATH])) == scope_id
    ]

    # a job counts as cancelled only when core says so: one that finished meanwhile is left as it ended
    return [
      job_id for job_id in targets
      if self._call_core(self._CMD_CANCEL, { self._JOB_EXPERT: self.EXPERT_NAME, self._JOB_ID: job_id }, repo)
      .get(self._JOB_CANCELLED) is True
    ]

  # ------------------------------------------------------------------
  def _read_request_scope(self, job_dir: Path) -> str | None:
    """
    Return the scope a job's request names.

    Args:
      job_dir: The job's directory.

    Returns:
      The request's scope id, or `None` when the request is missing, unreadable, not an object or names no scope.
    """

    # an unreadable request names no scope
    try:
      request = json.loads((job_dir / self._BLOCK_REQUEST_FILE).read_text(encoding = _ENCODING))
    except ( OSError, ValueError ):
      return None

    # only a string scope id counts
    scope_id = request.get(self._PAYLOAD_SCOPE_ID) if isinstance(request, dict) else None
    return scope_id if isinstance(scope_id, str) else None

  # ------------------------------------------------------------------
  def query_job_dir(self, *, repo: Path, expert: str, job_id: str) -> Path | None:
    """
    Return the directory of one job of an expert, as core lists it.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose jobs are listed.
      job_id: Identifier of the job.

    Returns:
      The job's directory, or `None` when core lists no job of that id for the expert.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    listing = self._run_core([ self._CMD_LIST_JOBS, self._ARG_EXPERT, expert, self._ARG_CWD, str(repo) ], {}, repo)

    # the job dir layout is core's own, so the path is taken from core's listing, never composed here
    for entry in listing if isinstance(listing, list) else []:
      path = entry.get(self._JOB_PATH) if isinstance(entry, dict) else None
      if isinstance(path, str) and entry.get(self._JOB_ID) == job_id:
        return Path(path)
    return None

  # ------------------------------------------------------------------
  def dispatch_tag_curator(self, *,
                           repo: Path,
                           surface: str,
                           payload: dict,
                           collected_tags: dict) -> dict:
    """
    Queue a `wiki.tag-curator` job for one tag surface via `dispatch-job`.

    Forwards the caller's `payload` verbatim (core writes it to
    `request.json` unchanged) and stages the surface's tag census as the
    job's `context/collected_tags.json`, which no file on disk holds.

    Guarantees:
      - The caller's `payload` reaches `request.json` unchanged; no field is added, renamed, or
        removed here.
      - The `dedup_key` combines the normalize-tags kind with the surface id, so repeated
        dispatches for one surface collapse into one pending job while other surfaces stay
        independent.
      - A finished earlier job for the surface never blocks the dispatch; a queued or running job still
        collapses the repeat.

    Args:
      repo: Absolute path to the repository root.
      surface: Tag-surface id the job canonises — a configured wiki scope id,
        or the reserved id of the generated domain-doc tree.
      payload: Caller-assembled request dict (`kind`, surface, dictionary path).
      collected_tags: The surface's tag census, staged as the job's
        `context/collected_tags.json`.

    Returns:
      Parsed JSON response from `dispatch-job`, typically
      `{"job_id": "<id>", "queue_path": "<abs-path>"}`.
    """

    # Contract:
    # The caller's `payload` reaches `request.json` unchanged — this method NEVER adds, renames, or
    # removes a payload field.

    # Contract:
    # The `dedup_key` MUST combine the normalize-tags kind with the surface id, so repeated
    # dispatches for one surface collapse into one pending job while other surfaces stay independent.

    # Contract:
    # A finished earlier job for the surface MUST NOT block the dispatch;
    # a queued or running job still collapses the repeat into itself.

    # the census exists only in memory, so it rides as inline context rather than a path manifest
    bundle: dict = {
      "expert":         self.EXPERT_TAG_CURATOR,
      "payload":        payload,
      "context_inline": { self._CONTEXT_COLLECTED_TAGS: json.dumps(collected_tags) },
      "result":         self._build_result_entries([ self._RESULT_ALIAS_MAP ]),
      "dedup_key":      f"{self.KIND_NORMALIZE_TAGS}:{surface}",
    }
    self._retire_finished(repo, bundle)
    return self._call_core(self._CMD_DISPATCH, bundle, repo)

  # ------------------------------------------------------------------
  def dispatch_terms_curator(self, *,
                             repo: Path,
                             files: list[str],
                             dedup_key: str,
                             include_review: bool = False) -> dict:
    """
    Queue a `wiki.terms-curator` job that curates the terms of the given documents.

    Guarantees:
      - The caller's `dedup_key` reaches core verbatim; it is never prefixed, rewritten or derived.
      - The queued request is a terms `curate` request over exactly the given `files`, under the terms protocol; no
        document is added to or dropped from the list.
      - The request carries `include_review` true only when the caller passes `include_review` true; otherwise the
        key is absent and the curator leaves documents under review alone.
      - A finished earlier job under the same `dedup_key` never blocks the dispatch; a queued or running job
        still collapses the repeat.

    Args:
      repo: Absolute path to the repository root.
      files: Repo-relative documents the job names; the curator reads them from the working tree.
      dedup_key: Key that collapses repeats of one unit of work.
      include_review: Whether the curator may edit documents under an open review round; false by default.

    Returns:
      Parsed JSON response from `dispatch-job`.
    """

    # Contract:
    # The caller's `dedup_key` reaches core verbatim — this method NEVER prefixes, rewrites, or derives it,
    # because callers build the key that collapses repeats of one unit of work.

    # Contract:
    # The queued request is a terms `curate` request over exactly the given `files`, under the terms protocol; no
    # document is added to or dropped from the list. It carries `include_review` true only when the caller passes
    # `include_review` true; otherwise the key is absent and the curator leaves documents under review alone.

    # Contract:
    # A finished earlier job under the same `dedup_key` MUST NOT block the dispatch;
    # a queued or running job still collapses the repeat into itself.

    # a curate request over the named documents, open to documents under review only when the caller says so; the
    # curator reads them from the working tree by path, so nothing is copied into the job
    bundle: dict = {
      "expert":    self.EXPERT_TERMS_CURATOR,
      "payload":   {
        self._PAYLOAD_KIND: self._TERMS_KIND_CURATE,
        self._PAYLOAD_ROLE: self._TERMS_ROLE,
        self._TERMS_FILES:  list(files),
        **( { self._TERMS_INCLUDE_REVIEW: True } if include_review else {} ),
      },
      "protocols": [ self._TERMS_PROTOCOL ],
      "dedup_key": dedup_key,
    }
    self._retire_finished(repo, bundle)
    return self._call_core(self._CMD_DISPATCH, bundle, repo)

  # ------------------------------------------------------------------
  def query_daemon_run_here(self, repo: Path) -> dict:
    """
    Ask core whether the runtime daemon runs from this checkout.

    Guarantees:
      - The answer is always a JSON object; a reply from core that is not an object is answered as an empty one.
      - The check never writes; asking changes neither the daemon gate nor any other state.

    Args:
      repo: Absolute path to the repository root.

    Returns:
      The verdict object, with the state of the daemon gate and, for another checkout, its host and path.
    """

    # Contract:
    # The answer is always a JSON object: a reply from core that is not an object is answered as an empty one,
    # so a caller reading a verdict key never meets a non-mapping.

    # Contract:
    # The check NEVER writes — neither the daemon gate nor any other state is changed by asking.

    # core compares this checkout with the daemon gate and names the entry its verdict rests on
    verdict = self._run_core(
      [ self._CMD_DAEMON_RUN_HERE, self._RUN_HERE_CHECK, self._ARG_CWD, str(repo), self._ARG_JSON ], {}, repo,
    )
    return verdict if isinstance(verdict, dict) else {}

  # ------------------------------------------------------------------
  def save_setting(self, *, repo: Path, section: str, key: str, value: object, layer: str) -> None:
    """
    Write one nested settings value on one layer via core.

    Guarantees:
      - Only the named `key` on the named `layer` changes; every other key of the section and the other settings
        layer stay as they were.

    Args:
      repo: Absolute path to the repository root.
      section: Top-level settings-section name.
      key: Slash-separated path of the nested key inside the section.
      value: JSON-serializable value to store.
      layer: Settings layer to write, `tracked` or `local`.
    """

    # Contract:
    # Only the named `key` on the named `layer` changes; every other key of the section and the other settings
    # layer stay as they were.

    # one nested value on one layer; core keeps the rest of the section and the other layer as they are
    self._run_core(
      [ self._CMD_SETTINGS_SET, section, self._ARG_SCOPE, layer, self._ARG_KEY, key,
        self._ARG_VALUE, json.dumps(value), self._ARG_CWD, str(repo) ],
      {}, repo,
    )

  # ------------------------------------------------------------------
  def delete_setting(self, *, repo: Path, section: str, key: str, layer: str) -> None:
    """
    Remove one nested settings key from one layer via core.

    Guarantees:
      - Only the named `key` leaves the named `layer`; every other key of the section and the other settings
        layer stay as they were.

    Args:
      repo: Absolute path to the repository root.
      section: Top-level settings-section name.
      key: Slash-separated path of the nested key inside the section.
      layer: Settings layer to change, `tracked` or `local`.
    """

    # Contract:
    # Only the named `key` leaves the named `layer`; every other key of the section and the other settings
    # layer stay as they were.

    # one nested key leaves one layer; an absent key is no failure
    self._run_core(
      [ self._CMD_SETTINGS_SET, section, self._ARG_SCOPE, layer, self._ARG_KEY, key, self._ARG_DELETE,
        self._ARG_CWD, str(repo) ],
      {}, repo,
    )

  # ------------------------------------------------------------------
  def _retire_finished(self, repo: Path, bundle: dict) -> None:
    """
    Retire the finished jobs that would hold any of the bundle's dedup keys, via `retire-jobs`, one call per key.

    Best-effort: a failed call is reported to the core error ledger and the dispatch still goes ahead, answering
    `already-queued` exactly as it would without the retire, so the caller still sees why nothing new was queued.

    Notes:
      - A failed `retire-jobs` call is reported to the core error ledger as a warning incident keyed per expert; the
        plugin remembers that incident as open for the repository only when core recorded the report, and a report
        that could not be delivered or that core refused leaves nothing remembered.
      - The next successful retire for the same expert in the same repository closes that incident through core's
        `error-record --resolve`.
      - A success with no incident remembered as open spawns nothing.
      - A close that core did not accept stays remembered as open and is retried on the next success.

    Args:
      repo: Absolute path to the repository root.
      bundle: The dispatch bundle about to be queued; its `expert` and `dedup_key` (one key, or a list of keys)
        address the jobs to retire.
    """

    # Domain(runtime.jobs):
    # # Releasing a finished request nobody collects
    # A request whose answer is applied by the expert itself, with no one reading the answer back, is
    # never acknowledged by its caller, so a finished request would hold its deduplication key until the
    # queue is cleaned up days later and every repeat ask would be swallowed. Such a caller therefore
    # releases the finished requests under the key just before it asks again; a request still waiting or
    # running is left alone and the repeat joins it. The release is a courtesy, not a condition: when it
    # fails, the ask still goes out and simply meets the old request, as it did before.

    # the expert's retire incident
    incident = f"{self.INCIDENT_RETIRE_PREFIX}{bundle[self._JOB_EXPERT]}"

    # a failed retire must not stop the dispatch — it goes to the error ledger and is marked open here, and the
    # dispatch's own answer reports what happened to the request
    # core retires by one string key, so a batch's keys are retired one by one, and one key's failure never
    # keeps the others held
    held = bundle[self._JOB_DEDUP_KEY]
    failures: list[str] = []
    for key in held if isinstance(held, list) else [ held ]:
      try:
        self._call_core(
          self._CMD_RETIRE, { self._JOB_EXPERT: bundle[self._JOB_EXPERT], self._JOB_DEDUP_KEY: key }, repo,
        )
      except (RuntimeError, ValueError) as error:
        # waiver: a stdlib exception carries no class_name accessor; its class name is the varying detail of the
        # report
        failures.append(f"{type(error).__name__}: {error}")

    # guard: a failed retire is reported and the incident stays open
    if failures:
      self.report_open(repo, cause = self._CAUSE_RETIRE_FAILED, incident = incident, detail = "; ".join(failures))
      return

    # the success is the proof the condition cleared
    self.close_open_incident(repo, incident)

  # ------------------------------------------------------------------
  @classmethod
  def _build_result_entries(cls, names: list[str]) -> list[dict[str, str]]:
    """
    Wrap result filenames into the entries a bundle's `result` carries.

    Args:
      names: The plain filenames the expert is expected to fill.

    Returns:
      One `{"path": "result/<name>"}` entry per filename, in the same order.
    """
    # a result entry names its file the way a response does: under the result bucket
    return [ { cls._ENTRY_PATH: f"{cls._RESULT_BUCKET}/{name}" } for name in names ]

  # ------------------------------------------------------------------
  def report_open(self,
                  repo: Path,
                  *,
                  cause: str,
                  incident: str,
                  detail: str,
                  severity: str = SEVERITY_WARN) -> None:
    """
    Open or extend an incident in the core error ledger and remember it as open.

    Best-effort: a report that cannot be delivered never raises into the caller.

    Notes:
      - The incident is remembered as open for the repository, whatever its severity, only when core recorded the
        report; a report that could not be delivered, that core refused, or that core did not take within the call's
        time limit leaves nothing remembered.
      - A call that ran out of its time limit is remembered by `has_timed_out`.

    Args:
      repo: Absolute path to the repository root.
      cause: Stable cause token of the failure.
      incident: Stable incident key that repeated reports fold into.
      detail: One line about this occurrence.
      severity: How soon the operator must act, `SEVERITY_WARN` or `SEVERITY_INFO`.
    """
    # only a report core recorded opened an incident, so only that one is remembered as open
    if self._report_incident(repo, cause = cause, incident = incident, detail = detail, severity = severity):
      self._mark_open(self._incident_marker(repo, incident))

  # ------------------------------------------------------------------
  def close_open_incident(self, repo: Path, incident: str) -> None:
    """
    Close an incident remembered as open for the repository, through core's `error-record --resolve`.

    Notes:
      - With nothing remembered under the key, nothing is spawned.
      - The incident stays remembered when core did not accept the close, so a later call retries.
      - A close that ran out of its time limit is remembered by `has_timed_out`.

    Args:
      repo: Absolute path to the repository root.
      incident: Stable incident key in the core error ledger.
    """
    marker = self._incident_marker(repo, incident)

    # guard: no incident under the key is marked open, so nothing needs closing in core
    if not marker.is_file():
      return

    # the marker goes only once core took the close
    if self._resolve_incident(repo, incident):
      self._clear_mark(marker)

  # ------------------------------------------------------------------
  def close_incident(self, repo: Path, incident: str) -> bool:
    """
    Close an incident of the core error ledger, whether or not it is remembered as open here.

    Notes:
      - Once core accepts the close, the incident is no longer remembered as open for the repository.
      - A close that core did not accept leaves what is remembered as it stands.
      - A close that ran out of its time limit is remembered by `has_timed_out`.

    Args:
      repo: Absolute path to the repository root whose ledger holds the incident.
      incident: Stable incident key to close.

    Returns:
      `True` when core accepted the close, `False` otherwise.
    """
    # the record goes only once core took the close
    if not self._resolve_incident(repo, incident):
      return False
    self._clear_mark(self._incident_marker(repo, incident))
    return True

  # ------------------------------------------------------------------
  def query_waiting_incidents(self, repo: Path) -> list[dict]:
    """
    List the incidents of the repository's error ledger that still wait for a close, whoever opened them.

    Args:
      repo: Absolute path to the repository root.

    Returns:
      The ledger rows of the incidents that are open or wait for the operator.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      ValueError: When core answered with anything but a JSON array.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    # the ledger folds its journal once for every state, and the closed incidents are dropped here
    listing = self._run_core([ self._CMD_ERROR_LIST, self._ARG_STATE, self._STATE_ALL ], {}, repo)

    # guard: an answer that is no list says nothing about what waits, and must not read as an empty ledger
    if not isinstance(listing, list):
      raise ValueError(f"error-list answered with {type(listing).__name__}, not a list")
    return [
      row for row in listing
      if isinstance(row, dict) and row.get(self._ROW_STATE) in self._STATES_WAITING
      and isinstance(row.get(self.ROW_INCIDENT), str)
    ]

  # ------------------------------------------------------------------
  def probe_retire(self, repo: Path, expert: str) -> None:
    """
    Prove that core retires finished jobs of an expert, retiring none.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose retire is probed.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    self._call_core(
      self._CMD_RETIRE, { self._JOB_EXPERT: expert, self._JOB_DEDUP_KEY: self._PROBE_DEDUP_KEY }, repo,
    )

  # ------------------------------------------------------------------
  @classmethod
  def note_incident_evidence(cls, repo: Path, incident: str, fragments: list[str]) -> None:
    """
    Remember the text fragments an incident was opened over, replacing the ones remembered before.

    Notes:
      - Writes the incident's open record, creating it when missing, so the incident then counts as remembered open.

    Args:
      repo: Absolute path to the repository root.
      incident: Stable incident key in the core error ledger.
      fragments: The text fragments to remember; an empty list remembers none.

    Raises:
      OSError: When the record cannot be written.
    """
    marker = cls._incident_marker(repo, incident)
    cls._write_mark(marker, { **cls._read_mark(marker), cls._MARK_EVIDENCE: list(fragments) })

  # ------------------------------------------------------------------
  @classmethod
  def read_incident_evidence(cls, repo: Path, incident: str) -> list[str]:
    """
    Return the text fragments an incident was opened over; empty when none are remembered.

    Args:
      repo: Absolute path to the repository root.
      incident: Stable incident key in the core error ledger.

    Returns:
      The remembered fragments.
    """
    fragments = cls._read_mark(cls._incident_marker(repo, incident)).get(cls._MARK_EVIDENCE)
    return [ item for item in fragments if isinstance(item, str) ] if isinstance(fragments, list) else []

  # ------------------------------------------------------------------
  @classmethod
  def mark_document_requeued(cls, repo: Path, dedup_key: str) -> None:
    """
    Remember that a document has had its one more curator job.

    Args:
      repo: Absolute path to the repository root.
      dedup_key: Dedup key the document's job is queued under.

    Raises:
      OSError: When the record cannot be written.
    """
    cls._write_mark(cls._requeue_marker(repo, dedup_key), { cls._MARK_DEDUP_KEY: dedup_key })

  # ------------------------------------------------------------------
  @classmethod
  def is_document_requeued(cls, repo: Path, dedup_key: str) -> bool:
    """
    Tell whether a document has had its one more curator job.

    Args:
      repo: Absolute path to the repository root.
      dedup_key: Dedup key the document's job is queued under.

    Returns:
      `True` when the job is remembered for the document, `False` otherwise.
    """
    return cls._requeue_marker(repo, dedup_key).is_file()

  # ------------------------------------------------------------------
  def forget_requeued_documents(self, repo: Path, held: set[str]) -> None:
    """
    Forget the one more curator job of every document that no longer waits for anything.

    Notes:
      - A document whose job has not finished stays remembered, since that job may open an incident again.
      - Reads the curator's queue only when some record is a candidate for removal.

    Args:
      repo: Absolute path to the repository root.
      held: Dedup keys of the documents that still have a waiting incident.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      OSError: When a record cannot be removed.
      ValueError: When the core subprocess stdout is not valid JSON text.
    """
    folder = Path(repo) / self._REQUEUED_REL

    # guard: no document was ever given a further job
    if not folder.is_dir():
      return
    kept = { self._requeue_marker(repo, key) for key in held }
    stale = [ marker for marker in folder.iterdir() if marker not in kept ]

    # guard: every remembered document still waits, so the queue is not read
    if not stale:
      return

    # a job still queued or running may open an incident again, so its document stays remembered
    unfinished = self.query_unfinished_dedup_keys(repo = repo, expert = self.EXPERT_TERMS_CURATOR)
    for marker in stale:
      if self._read_mark(marker).get(self._MARK_DEDUP_KEY) not in unfinished:
        marker.unlink(missing_ok = True)

  # ------------------------------------------------------------------
  @classmethod
  def find_open_marks(cls, repo: Path) -> dict[Path, int]:
    """
    List the open-incident records of a repository with the time each was last written.

    Args:
      repo: Absolute path to the repository root.

    Returns:
      The modification time in nanoseconds by record path; empty when the records cannot be read.
    """
    # a directory that is missing or cannot be read remembers nothing
    try:
      return { marker: marker.stat().st_mtime_ns for marker in (Path(repo) / cls._OPEN_INCIDENTS_REL).iterdir() }
    except OSError:
      return {}

  # ------------------------------------------------------------------
  @classmethod
  def forget_closed_incidents(cls, repo: Path, marks: dict[Path, int], waiting: set[str]) -> None:
    """
    Forget the incidents that somebody else closed in the ledger.

    Notes:
      - A record written since it was listed belongs to an incident opened again meanwhile and stays.

    Args:
      repo: Absolute path to the repository root.
      marks: The open-incident records as `find_open_marks` listed them before the ledger was read.
      waiting: Keys of the incidents the ledger still holds open.
    """
    kept = { cls._incident_marker(repo, key) for key in waiting }
    listed = cls.find_open_marks(repo)
    for marker, written in marks.items():
      if marker not in kept and listed.get(marker) == written:
        cls._clear_mark(marker)

  # ------------------------------------------------------------------
  @classmethod
  def has_open_incidents(cls, repo: Path) -> bool:
    """
    Tell whether any incident is remembered as open for a repository.

    Args:
      repo: Absolute path to the repository root.

    Returns:
      `True` when at least one incident is remembered, `False` when none is or the records cannot be read.
    """
    # a directory that is missing or cannot be read remembers nothing
    try:
      return any((Path(repo) / cls._OPEN_INCIDENTS_REL).iterdir())
    except OSError:
      return False

  # ------------------------------------------------------------------
  @staticmethod
  def _read_mark(marker: Path) -> dict:
    """
    Read what an open-incident record holds; empty for a missing, empty or unreadable one.

    Args:
      marker: Path of the open-incident record.

    Returns:
      The record's object; empty also when it holds no JSON object.
    """
    try:
      held = json.loads(marker.read_text(encoding = _ENCODING))
    except (OSError, ValueError):
      return {}
    return held if isinstance(held, dict) else {}

  # ------------------------------------------------------------------
  @staticmethod
  def _write_mark(marker: Path, held: dict) -> None:
    """
    Write what an open-incident record holds, creating the record when it is missing.

    Args:
      marker: Path of the open-incident record.
      held: The object to store, replacing what the record held.

    Raises:
      OSError: When the record or its directory cannot be written.
    """
    marker.parent.mkdir(parents = True, exist_ok = True)
    marker.write_text(json.dumps(held, ensure_ascii = False), encoding = _ENCODING)

  # ------------------------------------------------------------------
  @classmethod
  def is_incident_open(cls, repo: Path, incident: str) -> bool:
    """
    Tell whether an incident is remembered as open for a repository.

    Args:
      repo: Absolute path to the repository root.
      incident: Stable incident key in the core error ledger.

    Returns:
      `True` while the incident is remembered as open, `False` otherwise.
    """
    return cls._incident_marker(repo, incident).is_file()

  # ------------------------------------------------------------------
  @classmethod
  def _incident_marker(cls, repo: Path, incident: str) -> Path:
    """
    Locate the record that tells whether an incident is remembered as open for a repository.

    Notes:
      - The record's name is the incident key with its first `:` written as `.`, every later `:` as `%3A`, `%` as
        `%25`, `/` as `%2F` and a backslash as `%5C`.
      - A name that would exceed 255 bytes in UTF-8 becomes a readable prefix of itself, cut on a whole character,
        followed by `%H` and the SHA-256 hex digest of the whole incident key, so the record name stays within 255
        bytes. A name that fits is never changed.
      - Two different keys never share a record. Short names stay apart because no key prefix holds a `.`, so the
        first `.` of a name marks the first `:` of its key, and a short name never holds `%H`, since `%` is written
        only before `25`, `2F`, `5C` or `3A`. Two long keys share a record only when their digests match. Names of
        `wiki-retire:<expert>` keys are unchanged by this.

    Args:
      repo: Absolute path to the repository root.
      incident: Stable incident key in the core error ledger.

    Returns:
      The path of the open-incident record; it exists only while the incident is remembered as open.
    """
    return Path(repo) / cls._OPEN_INCIDENTS_REL / cls._marker_name(incident)

  # ------------------------------------------------------------------
  @classmethod
  def _requeue_marker(cls, repo: Path, dedup_key: str) -> Path:
    """
    Locate the record that tells whether a document has had its one more curator job.

    Args:
      repo: Absolute path to the repository root.
      dedup_key: Dedup key the document's job is queued under.

    Returns:
      The path of the record, named by the same rule as an open-incident record.
    """
    return Path(repo) / cls._REQUEUED_REL / cls._marker_name(dedup_key)

  # ------------------------------------------------------------------
  @classmethod
  def _marker_name(cls, key: str) -> str:
    """
    Return the file name a key's record is kept under.

    Args:
      key: Incident key or dedup key.

    Returns:
      The key made safe for a file name on every host, at most 255 bytes long.
    """
    # the key's prefix, a dot for its first colon, and the rest made filename-safe on every host
    prefix, colon, rest = key.partition(":")
    name = (
      prefix.translate(cls._MARKER_UNSAFE) + (colon and cls._MARKER_SEPARATOR) + rest.translate(cls._MARKER_UNSAFE)
    ).encode("utf-8")

    # a name too long for a file keeps its readable start, cut on a whole character, and the digest of the whole key
    if len(name) > cls._MARKER_NAME_MAX:
      digest = cls._MARKER_DIGEST + hashlib.sha256(key.encode("utf-8")).hexdigest()
      # waiver: `ignore` is the stdlib codec error-handler name, which drops the character the byte cut split
      kept = name[: cls._MARKER_NAME_MAX - len(digest)].decode("utf-8", errors = "ignore")
      return kept + digest

    # a name that fits is the encoded key itself
    return name.decode("utf-8")

  # ------------------------------------------------------------------
  @staticmethod
  def _mark_open(marker: Path) -> None:
    """
    Remember an incident as open.

    Notes:
      - A record that cannot be written is dropped and never raised into the caller.

    Args:
      marker: Open-incident record path of the incident to remember.
    """
    # a marker that cannot be written leaves the incident to the operator, never breaks the work it reports on
    try:
      marker.parent.mkdir(parents = True, exist_ok = True)
      marker.touch()
    # waiver: best-effort boundary — an unwritable runtime directory must not fail the work it reports on
    except OSError:
      pass

  # ------------------------------------------------------------------
  @staticmethod
  def _clear_mark(marker: Path) -> None:
    """
    Forget an incident that core has accepted as closed.

    Notes:
      - A record that cannot be removed is left in place and never raised into the caller; the close is retried
        on the next close of the same key, whatever closes it.

    Args:
      marker: Open-incident record path of the incident to forget.
    """
    # a marker that cannot be removed only costs one more resolve on the next close of the same key
    try:
      marker.unlink(missing_ok = True)
    # waiver: best-effort boundary — a stale marker is harmless, the next close of the key resolves again
    except OSError:
      pass

  # ------------------------------------------------------------------
  def _resolve_incident(self, repo: Path, incident: str) -> bool:
    """
    Ask core to close an incident in its error ledger via `error-record --resolve`.

    Notes:
      - A close that cannot be delivered, or that core does not take within the call's time limit, is reported as
        not done and never raised into the caller.
      - A close that ran out of its time limit is remembered by `has_timed_out`.

    Args:
      repo: Absolute path to the repository root whose ledger holds the incident.
      incident: Stable incident key to close.

    Returns:
      `True` when core accepted the close, `False` otherwise.
    """
    # core's ledger lives under the working directory of the verb, so it runs from the repo root;
    # an undeliverable close is reported as not done, never raised into the dispatch
    try:
      # waiver: stdlib subprocess idiom, the arguments are the error-record wire contract
      done = subprocess.run(
        [ sys.executable, str(self._cli), self._CMD_ERROR_RECORD, self._ARG_INCIDENT, incident, self._ARG_RESOLVE ],
        cwd = repo, capture_output = True, check = False,
        timeout = self._LEDGER_TIMEOUT_SEC,
      )
    # waiver: best-effort boundary — a close not delivered in time leaves the marker for the next close
    except subprocess.TimeoutExpired:
      self._timed_out = True
      return False
    # waiver: best-effort boundary — a close that cannot be delivered leaves the marker for the next close
    except (OSError, ValueError):
      return False

    # only a clean exit means core recorded the close
    return done.returncode == 0

  # ------------------------------------------------------------------
  def _report_incident(self, repo: Path, *, cause: str, incident: str, detail: str, severity: str) -> bool:
    """
    Open, or add to, a `plugin_error` incident at the given severity in the core error ledger.

    Notes:
      - A report that cannot be delivered, or that core does not take within the call's time limit, is dropped and
        never raised into the caller.
      - A report that ran out of its time limit is remembered by `has_timed_out`.

    Args:
      repo: Absolute path to the repository root whose ledger records the event.
      cause: Stable cause token of the failure.
      incident: Stable incident key repeated reports of the same condition fold into.
      detail: One line describing this occurrence.
      severity: The `--severity` wire value of the report.

    Returns:
      `True` when `error-record` exited 0, `False` when the report was not delivered in time or core refused it.
    """
    # core's ledger lives under the working directory of the verb, so it runs from the repo root;
    # a report that cannot be delivered is dropped, never raised into the work it reports on
    try:
      # waiver: stdlib subprocess idiom, the arguments are the error-record wire contract
      done = subprocess.run(
        [ sys.executable, str(self._cli), self._CMD_ERROR_RECORD, self._ARG_KIND, self._KIND_PLUGIN_ERROR,
          self._ARG_CAUSE, cause, self._ARG_INCIDENT, incident, self._ARG_SEVERITY, severity,
          self._ARG_DETAIL, detail ],
        cwd = repo, capture_output = True, check = False,
        timeout = self._LEDGER_TIMEOUT_SEC,
      )
    # waiver: best-effort boundary — a report not delivered in time is dropped, never raised into the caller
    except subprocess.TimeoutExpired:
      self._timed_out = True
      return False
    # waiver: best-effort boundary — a report that cannot be delivered is dropped, never raised into the caller
    except (OSError, ValueError):
      return False

    # only a clean exit means core recorded the event and holds the incident open
    return done.returncode == 0

  # ------------------------------------------------------------------
  @classmethod
  def _merge_dictionary_anchor(cls, repo: Path, payload: dict) -> dict:
    """
    Union the advisory dictionary's values into a classify payload's anchor.

    Args:
      repo: Absolute path to the repository root.
      payload: The caller's curation payload.

    Returns:
      The payload with every dictionary value present in `existing_tags`
      (dictionary-only values carrying a zero count and no examples), or the
      caller's own payload object when the kind is not `classify` or the
      dictionary holds nothing.
    """

    # Domain(wiki.taxonomy):
    # # Anchoring a classification to the settled vocabulary, not only the live one
    # A classification anchors to the values already spoken for, so it reuses one instead of coining a
    # synonym beside it. Read from the nodes alone, that set is only what is worn right now: a value
    # settled by an earlier canon but currently worn by nobody is invisible, and the very drift the canon
    # resolved starts again. The settled vocabulary is therefore folded in beside the live census, each
    # value appearing once whichever side it came from, and a value the census never saw is marked as worn
    # by no one — evidence enough to reuse it, and honest about how little is behind it.

    # only classify carries an anchor — every other kind is forwarded verbatim
    if payload.get(cls._PAYLOAD_KIND) != cls.KIND_CLASSIFY:
      return payload
    listed = _tags.dictionary_values(repo)

    # guard: no dictionary on disk — the collected census stands as the whole anchor
    if not listed:
      return payload

    # fold each recorded value into its axis, keeping the census entry when both sides carry it
    anchor = payload.get(cls._PAYLOAD_EXISTING_TAGS)
    anchor = anchor if isinstance(anchor, dict) else {}
    axes = dict(anchor.get(_tags.COLLECT_AXES) or {})
    for axis, values in listed.items():
      entries = list(axes.get(axis) or [])
      known = { e.get(cls._ANCHOR_VALUE) for e in entries if isinstance(e, dict) }
      entries += [
        { cls._ANCHOR_VALUE: value, cls._ANCHOR_COUNT: 0, cls._ANCHOR_EXAMPLES: [] }
        for value in values if value not in known
      ]
      axes[axis] = entries
    return { **payload, cls._PAYLOAD_EXISTING_TAGS: { **anchor, _tags.COLLECT_AXES: axes } }

  # ------------------------------------------------------------------
  def dispatch_domain_writer(self, *,
                             repo: Path,
                             group: str,
                             payload: dict,
                             result_names: list[str]) -> dict:
    """
    Queue a `wiki.domain-writer` job for one domain group via `dispatch-job`.

    The job returns the group's folder note and its stale block docs as result
    files, which `domain-collect` later lands in the generated tree.

    Guarantees:
      - The caller's `payload` reaches `request.json` unchanged; no field is added, renamed, or
        removed here.
      - The `dedup_key` combines the domain-spec kind with the group key, so repeated dispatches
        for one group collapse into one pending job while other groups stay independent.

    Args:
      repo: Absolute path to the repository root.
      group: Dot-separated domain group key the job regenerates.
      payload: Caller-assembled request dict (`kind`, group, gloss, docs,
        stale_docs, folder_note_path, hash, language, catalog_blocks, catalog_groups).
      result_names: File names the job returns under `result/` — the folder note's
        and every stale doc's.

    Returns:
      Parsed JSON response from `dispatch-job`, typically
      `{"job_id": "<id>", "queue_path": "<abs-path>"}`.
    """

    # Contract:
    # The caller's `payload` reaches `request.json` unchanged — this method NEVER adds, renames, or
    # removes a payload field.

    # Contract:
    # The `dedup_key` MUST combine the domain-spec kind with the group key, so repeated dispatches
    # for one group collapse into one pending job while other groups stay independent.

    # the bundle core reads off stdin — layout, config.json and READY ordering stay core's; the
    # writer returns its files in the declared result slots, never in the working tree
    bundle: dict = {
      "expert":    self.EXPERT_DOMAIN_WRITER,
      "payload":   payload,
      "result":    self._build_result_entries(list(result_names)),
      "dedup_key": f"{self.KIND_DOMAIN_SPEC}:{group}",
    }
    return self._call_core(self._CMD_DISPATCH, bundle, repo)

  # ------------------------------------------------------------------
  def query_jobs(self, *, repo: Path, expert: str) -> list[dict]:
    """
    List one expert's job bundles via `list-jobs`.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name whose queue is listed.

    Returns:
      Core's job descriptors, each carrying `expert`, `job_id`, `path`, and `status`; empty when
      core answered with anything but a JSON array, and any entry that is not an object is dropped.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    listing =self._run_core([ self._CMD_LIST_JOBS, self._ARG_EXPERT, expert, self._ARG_CWD, str(repo) ], {}, repo)
    return [ entry for entry in listing if isinstance(entry, dict) ] if isinstance(listing, list) else []

  # ------------------------------------------------------------------
  def query_job(self, *, repo: Path, expert: str, job_id: str) -> dict:
    """
    Read one job's status and response via `collect-job`.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name the job was dispatched to.
      job_id: The job's identifier.

    Returns:
      Core's `{status, response}` dict for the job; empty when core answered with a JSON value
      that is not an object.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    return self._call_core(self._CMD_COLLECT, { self._JOB_EXPERT: expert, self._JOB_ID: job_id }, repo)

  # ------------------------------------------------------------------
  def consume_job(self, *, repo: Path, expert: str, job_id: str) -> dict:
    """
    Retire one job via `consume-job`, releasing its dedup key.

    Args:
      repo: Absolute path to the repository root.
      expert: Expert name the job was dispatched to.
      job_id: The job's identifier.

    Returns:
      Core's `{"status": "ok"}` acknowledgement; empty when core answered with a JSON value that
      is not an object.

    Raises:
      RuntimeError: When the core subprocess exits non-zero.
      json.JSONDecodeError: When the core subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the core subprocess stdout is not valid UTF-8 text.
    """
    return self._call_core(self._CMD_CONSUME, { self._JOB_EXPERT: expert, self._JOB_ID: job_id }, repo)

  # ------------------------------------------------------------------
  def _call_core(self, subcommand: str, body: dict, repo: Path) -> dict:
    """
    Invoke `lazycortex-core <subcommand>` with a JSON body on stdin.

    Sets `LAZY_REPO_ROOT` in the subprocess environment so core can
    find the repo's settings without additional arguments.

    Args:
      subcommand: One of the `_CMD_*` class constants.
      body: Payload dict serialised to JSON on stdin.
      repo: Absolute path to the repository root.

    Returns:
      Parsed JSON object from the subprocess stdout; empty when core printed a JSON value that is
      not an object.

    Raises:
      RuntimeError: When the subprocess exits non-zero.
      json.JSONDecodeError: When the subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the subprocess stdout is not valid UTF-8 text.
    """
    # every body-in verb answers with one JSON object
    parsed = self._run_core([ subcommand ], body, repo)
    return parsed if isinstance(parsed, dict) else {}

  # ------------------------------------------------------------------
  def _run_core(self, argv: list[str], body: dict, repo: Path) -> object:
    """
    Run `lazycortex-core` with the given arguments and a JSON body on stdin.

    Args:
      argv: The subcommand followed by any command-line flags it takes.
      body: Payload dict serialised to JSON on stdin.
      repo: Absolute path to the repository root.

    Returns:
      The parsed JSON value the subprocess printed.

    Raises:
      RuntimeError: When the subprocess exits non-zero.
      json.JSONDecodeError: When the subprocess stdout is not valid JSON.
      UnicodeDecodeError: When the subprocess stdout is not valid UTF-8 text.
    """

    # Domain(plugin.boundaries):
    # # Exchange across a plugin boundary: JSON in, JSON out
    # Reaching for another plugin's functionality means running its executable as a separate process: the
    # request body goes to it as JSON on standard input, the answer is taken back as JSON from standard
    # output. Importing the other side's code is forbidden: the link is held at the level of data, not of
    # modules. The repository path is handed over through the environment so the receiving side reads its
    # own settings itself and the caller never retells fields it does not own. A non-zero exit code is a
    # refusal in full: there is no answer, and the error raised to the caller carries whatever the process
    # managed to print.

    # run core with the repo root exported, the body on stdin
    env = os.environ.copy()
    env[self._ENV_REPO_ROOT] = str(repo)
    proc = subprocess.run(
      [ sys.executable, str(self._cli), *argv ],
      input = json.dumps(body).encode(_ENCODING),
      capture_output = True,
      env = env,
      check = False,
    )

    # guard: non-zero exit from core — surface stdout+stderr for diagnosis; the output is taken as bytes, so the
    # exit status alone tells success from failure, and in the report a byte that is not valid text becomes a
    # replacement mark
    if proc.returncode != 0:
      raise RuntimeError(
        f"lazycortex-core {argv[0]} exit={proc.returncode} "
        f"stdout={proc.stdout.decode(_ENCODING, errors = _DECODE_LOSSY)!r} "
        f"stderr={proc.stderr.decode(_ENCODING, errors = _DECODE_LOSSY)!r}"
      )

    # the answer itself is parsed strictly: one that is not valid text is no answer, never a patched-up one
    return json.loads(proc.stdout)
