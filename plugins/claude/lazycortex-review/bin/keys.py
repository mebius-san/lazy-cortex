"""
Centralized frontmatter key names for the lazy-review lifecycle.

The review plugin reads and writes a fixed set of `review_*` frontmatter
keys across many modules. Defining them once here means a mistyped key surfaces
as an `AttributeError` at import time rather than as silent state corruption in
the running loop.

The same discipline extends to the other string tokens the lifecycle compares as
strings: audit severities, writer-phase / outcome value tokens, record / payload
dict-key names, tag prefixes, and job-dir filenames. Each container below holds
plain `str` constants whose values are byte-identical to the literals they
replace — they are NOT enums, so `value == Container.X` stays a string
comparison and parsed strings keep matching. The exceptions are the `StrEnum`s, whose members still compare
equal to the plain code strings.
"""
from __future__ import annotations

from enum import StrEnum

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class LangId(StrEnum):
  """
  The ISO 639-1 codes the review plugin carries texts in.

  One definition for the whole plugin — each member names one lockit file.

  Attributes:
    EN: English — the shipped floor every lookup falls back to and the language resolver
      returns when a vault names none.
    RU: Russian.
  """

  EN = "en"
  RU = "ru"


# ----------------------------------------------------------------------------------------
class PassageKind(StrEnum):
  """
  The origins a passage of a review document's prose can have when it counts as the operator's.

  Attributes:
    EDIT: The operator wrote it, or a submit carried it in from the operator's draft.
    COMMAND: A review commit landed it while an operator command stood open.
  """

  EDIT = "edit"
  COMMAND = "command"


# ----------------------------------------------------------------------------------------
class ReportVerdictKind(StrEnum):
  """
  The verdicts a report's writer gives on the operator's remarks.

  Attributes:
    SUFFICIENT: The plan suffices; fixing by the remarks reworks the same build.
    NEW_PLAN: The remarks need a new plan; fixing by them starts a new plan and a new build.
  """

  SUFFICIENT = "sufficient"
  NEW_PLAN = "new-plan"


# ----------------------------------------------------------------------------------------
class ValidationVerdictKind(StrEnum):
  """
  The verdicts a validator gives on whose document its findings ask to change.

  Attributes:
    FIX_DOCUMENT: The document under review must change to answer the findings.
    FIX_SOURCE: The validator's own document must change to take the variant of the document under review.
  """

  FIX_DOCUMENT = "fix-document"
  FIX_SOURCE = "fix-source"


# ----------------------------------------------------------------------------------------
class ContinuationKind(StrEnum):
  """
  Moves of the review loop the postman makes itself on a wake.

  The wake follows a finished expert job, an operator gesture or the entry of a review.

  A move is mechanical when it follows from the review class configuration and the note's frontmatter keys alone and
  the operator entered no text of their own; every other case is left to the coordinator.

  Attributes:
    NEXT_MAIN: A main writer finished and the next main writer takes the turn.
    LAST_MAIN: The last main writer finished and the turn passes to the operator.
    SHORTEN: A main writer's edit left a file above its size limit and the same writer was asked to shorten it.
    AUTORUN_APPROVE: The last main writer finished under autorun and the document is approved automatically.
    CLEAN_FINALIZE: The validators finished clean and the document is finalized.
    CLEAN_STOP: The validators finished clean and autorun stops.
    APPROVE: The operator ticked approve and the next phase was entered.
    APPROVE_AUTORUN: The operator ticked approve-autorun and the run began.
    APPROVE_SKIP_VALIDATION: The operator ticked approve-skip-validation and the validators were passed.
    SEND_BACK: The operator ticked send-back items and the cycle closed without approval.
    CLEAR_MULTI_TICKS: The operator ticked contradicting options and the ticks were cleared.
    WRITER_ANSWER: The operator answered a writer's callout and the writer was asked again.
    ENTRY_WRITER: A fresh start opened the review with its first writer.
    ENTRY_OPERATOR: A fresh submit opened the review on the operator's turn.
  """

  NEXT_MAIN = "next-main"
  LAST_MAIN = "last-main"
  SHORTEN = "shorten"
  AUTORUN_APPROVE = "autorun-approve"
  CLEAN_FINALIZE = "clean-finalize"
  CLEAN_STOP = "clean-stop"
  APPROVE = "approve"
  APPROVE_AUTORUN = "approve-autorun"
  APPROVE_SKIP_VALIDATION = "approve-skip-validation"
  SEND_BACK = "send-back"
  CLEAR_MULTI_TICKS = "clear-multi-ticks"
  WRITER_ANSWER = "writer-answer"
  ENTRY_WRITER = "entry-writer"
  ENTRY_OPERATOR = "entry-operator"


# ----------------------------------------------------------------------------------------
class HandoverKind(StrEnum):
  """
  Stable reasons a wake is left to the coordinator instead of a mechanical continuation.

  The values are stable identifiers: they are never reworded once published.

  Attributes:
    NOT_ACTIVE: The document is not under review.
    NO_CLASS: No review class covers the document.
    REPORT_CLASS: The document's review class is a report class.
    DIRTY_WORKTREE: The document has uncommitted changes.
    OPERATOR_COMMIT: A commit by the operator follows the review's last own commit.
    FOREIGN_BOT_BODY: Another system identity changed the document outside what it owns.
    HISTORY_UNREADABLE: The document's history cannot be read.
    OPEN_COMMAND: An operator command stands open.
    TICKED_ANSWER: A question option or a decision candidate is ticked.
    BANNER_GESTURE: A gesture box of the banner is ticked.
    SEND_BACK: A send-back item is ticked.
    PARSE_FAILED: The document does not parse.
    UNKNOWN_KEYS: The frontmatter carries unknown review keys.
    JOB_SHAPE: The finished jobs do not have the shape of a continuation.
    HISTORY_ENTRY_SHAPE: The writer's history entry is empty or spans several lines.
    NO_CASE: The document's state matches no continuation case.
    VALIDATOR_CONCERNS: A validator left concerns.
    BARRIER_OPEN: A validator of the barrier has not finished cleanly.
    HISTORY_EMPTY: The document's review log holds no line.
    REMOVALS_UNDECLARED: The writer did not say what its edit removed or turned down.
    JOURNAL_UNSORTED: The document carries an old journal nobody has sorted.
    QUESTION_AFTER_LANDING: An unanswered question or decision candidate stands after the landing.
    LANDING_FAILED: The landing failed.
    LANDING_UNFINISHED: The landing could not be finished or taken back.
    STALE_ANSWER: The operator committed after the main writer's dispatch, so its answer was left out in whole or
      in part.
    DISPATCH_REFUSED: The next writer's dispatch was refused.
    FINALIZE_REFUSED: The finalize was refused.
    FINALIZE_UNCOMMITTED: The finalize wrote the document but could not commit it.
    UNSIGNED_CALLOUT: An agent callout of the document carries no author signature.
    COORDINATOR_QUESTION: The operator answered a callout no writer of the class signed.
    TEXT_OUTSIDE_WRITER_BLOCK: The operator changed text outside the callouts of the class's writers.
    REVIEW_KEYS_CHANGED: The review's own frontmatter keys changed since its last own commit.
    MIXED_GESTURES: The operator's gestures call for more than one move.
    WRITER_IN_FLIGHT: A writer's job on the document is still in flight.
    VALIDATOR_CONDITION: A validator the approve would ask carries a condition of its own.
    FOLD_FAILED: The edit markers could not be folded.
    ENTRY_NOT_FRESH: The review entry resumes a cycle or is not fully seeded.
    PART_EDIT: The operator changed a part of the document.
    PART_WAITING: A part of the document holds an unanswered question or decision candidate.
    ERROR: Any other failure.
  """

  NOT_ACTIVE = "not-active"
  NO_CLASS = "no-class"
  REPORT_CLASS = "report-class"
  DIRTY_WORKTREE = "dirty-worktree"
  OPERATOR_COMMIT = "operator-commit"
  FOREIGN_BOT_BODY = "foreign-bot-body"
  HISTORY_UNREADABLE = "history-unreadable"
  OPEN_COMMAND = "open-command"
  TICKED_ANSWER = "ticked-answer"
  BANNER_GESTURE = "banner-gesture"
  SEND_BACK = "send-back"
  PARSE_FAILED = "parse-failed"
  UNKNOWN_KEYS = "unknown-keys"
  JOB_SHAPE = "job-shape"
  HISTORY_ENTRY_SHAPE = "history-entry-shape"
  NO_CASE = "no-case"
  VALIDATOR_CONCERNS = "validator-concerns"
  BARRIER_OPEN = "barrier-open"
  HISTORY_EMPTY = "history-empty"
  REMOVALS_UNDECLARED = "removals-undeclared"
  JOURNAL_UNSORTED = "journal-unsorted"
  QUESTION_AFTER_LANDING = "question-after-landing"
  LANDING_FAILED = "landing-failed"
  LANDING_UNFINISHED = "landing-unfinished"
  STALE_ANSWER = "stale-answer"
  DISPATCH_REFUSED = "dispatch-refused"
  FINALIZE_REFUSED = "finalize-refused"
  FINALIZE_UNCOMMITTED = "finalize-uncommitted"
  UNSIGNED_CALLOUT = "unsigned-callout"
  COORDINATOR_QUESTION = "coordinator-question"
  TEXT_OUTSIDE_WRITER_BLOCK = "text-outside-writer-block"
  REVIEW_KEYS_CHANGED = "review-keys-changed"
  MIXED_GESTURES = "mixed-gestures"
  WRITER_IN_FLIGHT = "writer-in-flight"
  VALIDATOR_CONDITION = "validator-condition"
  FOLD_FAILED = "fold-failed"
  ENTRY_NOT_FRESH = "entry-not-fresh"
  PART_EDIT = "part-edit"
  PART_WAITING = "part-waiting"
  ERROR = "error"


# ----------------------------------------------------------------------------------------
class LockitKey:
  """
  Keys of the user-visible strings the review plugin reads from its lockit files.
  """

  # The prefix of a banner body key; a banner state value follows it.
  BANNER_PREFIX = "banner."
  # The ready banner carrying one approval checkbox.
  BANNER_READY_SINGLE = "banner.ready-single"
  # The ready banner carrying the three approval checkboxes.
  BANNER_READY_TRIPLE = "banner.ready-triple"
  # The ready banner of a report class, carrying the accept box and the fix box.
  BANNER_READY_REPORT = "banner.ready-report"
  # The line above the boxes that states why the document stays above its size limit.
  BANNER_SIZE_WAIVER = "banner.size-waiver"
  # The line under a report banner's fix box when the writer's verdict is that the plan suffices.
  BANNER_REPORT_FIX_REWORK = "banner.report.fix-rework"
  # The line under a report banner's fix box when the writer's verdict is that a new plan is needed.
  BANNER_REPORT_FIX_REPLAN = "banner.report.fix-replan"
  # The report banner's line that a box ticked together with a text edit does not fire.
  BANNER_REPORT_SAME_COMMIT = "banner.report.same-commit"
  # The report banner's line that both boxes ticked at once fire neither.
  BANNER_REPORT_BOTH_TICKED = "banner.report.both-ticked"
  # The line written under a question whose several ticked options were all cleared.
  QUESTION_MULTI_TICKED = "question.multi-ticked"
  # The line written under a decision-candidate whose accept and reject boxes were both ticked and cleared.
  CANDIDATE_BOTH_TICKED = "candidate.both-ticked"
  # The line a report's in-process banner carries while the implementer's answer is owed.
  BANNER_REPORT_WAITING = "banner.report.waiting"
  # The banner's line above the list of the document's parts the review changed or that wait for the operator.
  BANNER_PARTS_TITLE = "banner.parts.title"
  # What the banner's list says of a part that waits for the operator's answer.
  BANNER_PARTS_WAITING = "banner.parts.waiting"
  # The ready banner's opening line after an autorun stopped.
  AUTORUN_STOP_LINE = "autorun.stop-line"
  # The prefix of an autorun stop-reason key; an `AutorunState` stop token follows it.
  AUTORUN_STOP_REASON_PREFIX = "autorun.stop-reason."
  # The in-process banner's progress line while an autorun is turning.
  AUTORUN_RUNNING_LINE = "autorun.running-line"
  # The explainer line under the `# Review log` heading.
  LOG_EXPLAINER = "log.explainer"
  # The explainer line under the `# History` heading.
  HISTORY_EXPLAINER = "history.explainer"
  # The explainer line of a journal written before the log and the history were told apart.
  HISTORY_EXPLAINER_LEGACY = "history.explainer-legacy"
  # The review log line of a send-back the watch worker made itself; `{count}` is the number of items sent back.
  HISTORY_SENT_BACK = "history.sent-back"


# The autorun cycle cap a review class gets when its config names none.
DEFAULT_AUTORUN_MAX_CYCLES = 7


# ----------------------------------------------------------------------------------------
class ReviewKey:
  """
  Frontmatter key names managed by the review lifecycle.

  Attributes:
    ACTIVE: Whether a document is opted into the review loop.
    ROUND: The current review round counter.
    APPROVED: The whole-document approval flag.
    PHASE: The current writer phase (`main`, `section`, ...).
    RESULT: The terminal apply-gate discriminator stamped at finalize.
    MARKER_STYLE: The edit-marker style pinned to the review cycle at open time.
    MAIN_DONE: The bracketed list of main writers already run.
    EXPERT: A per-document main-writer override.
    VALIDATION_ROUND: The post-approve validation-barrier round counter.
    SKIP_VALIDATION: Whether the operator chose to finalize without the validation barrier.
    AUTORUN: The autorun state, one of the `AutorunState` tokens.
    AUTORUN_CYCLES: The count of autorun cycles run in this review.
    PART: The mark of a document's part the open review changed.
    PREFIX: The shared prefix of every review-lifecycle frontmatter key.
    RETIRED: The retired key names, which only accept deletion and are never written again.
  """

  # Whether a document is opted into the review loop.
  ACTIVE = "review_active"
  # The current review round counter.
  ROUND = "review_round"
  # The whole-document approval flag.
  APPROVED = "review_approved"
  # The current writer phase (`main`, `section`, ...).
  PHASE = "review_phase"
  # The terminal apply-gate discriminator stamped at finalize.
  RESULT = "review_result"
  # The edit-marker style pinned to the review cycle at open time.
  MARKER_STYLE = "review_marker_style"
  # The bracketed list of main writers already run.
  MAIN_DONE = "review_main_done"
  # A per-document main-writer override.
  EXPERT = "review_expert"
  # The post-approve validation-barrier round counter.
  VALIDATION_ROUND = "review_validation_round"
  # Whether the operator chose to finalize without the validation barrier.
  SKIP_VALIDATION = "review_skip_validation"
  # The autorun state, one of the `AutorunState` tokens.
  AUTORUN = "review_autorun"
  # The count of autorun cycles run in this review.
  AUTORUN_CYCLES = "review_autorun_cycles"
  # The mark of a document's part the open review changed.
  PART = "review_part"
  # The shared prefix of every review-lifecycle frontmatter key.
  PREFIX = "review_"
  # The retired key names, which only accept deletion and are never written again.
  RETIRED: frozenset[str] = frozenset({ "review_concerns_auto_continue", "review_approved_with_concerns" })


# ----------------------------------------------------------------------------------------
class AutorunState:
  """
  Autorun state value tokens compared as strings.

  Attributes:
    RUNNING: The autorun is advancing the review loop on its own.
    CLEAN: The autorun stopped on a clean validator barrier after at least one automatic approve.
    CAP: The autorun stopped at the configured cycle cap.
    QUESTION: The autorun stopped because a writer raised a question for the operator.
  """

  # The autorun is advancing the review loop on its own.
  RUNNING = "running"
  # The autorun stopped on a clean validator barrier after at least one automatic approve.
  CLEAN = "clean"
  # The autorun stopped at the configured cycle cap.
  CAP = "cap"
  # The autorun stopped because a writer raised a question for the operator.
  QUESTION = "question"


# ----------------------------------------------------------------------------------------
class JobMarker:
  """
  Per-document job-marker field names in the runtime sidecar, and the wake token one carries.

  These name fields of `.runtime/lazy-review.jobs.json`, not frontmatter: the markers are
  runtime state the review system owns, invisible in the document and unreachable by a
  hand-edit (`job_markers.py`).

  Attributes:
    COORDINATOR_JOB: The id of the coordinator job currently in flight on the document.
    ACTIVE_JOB: The id of the expert job currently in flight on the document.
    PENDING_WAKE: The wake the postman raised and the watch worker has yet to consume.
    LAST_SEEN_SHA: The last git-watch item sha the wake worker judged for this document.
    VERDICT: The plan verdict the report's main writer gave in its last landed job.
    SOURCE_SECTIONS: The validation sections whose last landed verdict asked for the validator's own document to be
      fixed, their ids sorted and joined by single spaces.
    RETRIED_SHA: The `LAST_SEEN_SHA` a failed coordinator job was already dispatched again for.
    DISPATCH_SHA: The document's newest commit when its main writer job in flight was dispatched.
    DISPATCH_HEAD: The repository's newest commit when that job was dispatched, against which the document's parts
      are judged.
    EDITED_PARTS: The parts whose text was handed to a main writer and that no landed answer covers yet, their
      repo-relative paths joined by line breaks.
    STALL_SHA: The document's newest commit when the postman last woke its stalled review.
    JOB_DONE: The `PENDING_WAKE` value a landed expert payload raises.
    KIND_COORDINATOR: The `mark-job` CLI token selecting `COORDINATOR_JOB`.
    KIND_WRITER: The `mark-job` CLI token selecting `ACTIVE_JOB`.
  """

  # The id of the coordinator job currently in flight on the document.
  COORDINATOR_JOB = "coordinator_job"
  # The id of the expert job currently in flight on the document.
  ACTIVE_JOB = "active_job"
  # The wake the postman raised and the watch worker has yet to consume.
  PENDING_WAKE = "pending_wake"
  # The last git-watch item sha the wake worker judged for this document.
  LAST_SEEN_SHA = "last_seen_sha"
  # The plan verdict the report's main writer gave in its last landed job.
  VERDICT = "verdict"
  # The validation sections whose last landed verdict asked for the validator's own document to be fixed, their ids
  # sorted and joined by single spaces.
  SOURCE_SECTIONS = "source_sections"
  # The `LAST_SEEN_SHA` a failed coordinator job was already dispatched again for.
  RETRIED_SHA = "retried_sha"
  # The document's newest commit when its main writer job in flight was dispatched.
  DISPATCH_SHA = "dispatch_sha"
  # The repository's newest commit when that job was dispatched, against which the document's parts are judged.
  DISPATCH_HEAD = "dispatch_head"
  # The parts whose text was handed to a main writer and that no landed answer covers yet, their repo-relative paths
  # joined by line breaks.
  EDITED_PARTS = "edited_parts"
  # The document's newest commit when the postman last woke its stalled review.
  STALL_SHA = "stall_sha"
  # The `PENDING_WAKE` value a landed expert payload raises.
  JOB_DONE = "job-done"
  # The `mark-job` CLI token selecting `COORDINATOR_JOB`.
  KIND_COORDINATOR = "coordinator"
  # The `mark-job` CLI token selecting `ACTIVE_JOB`.
  KIND_WRITER = "writer"


# ----------------------------------------------------------------------------------------
class ReviewStatus:
  """
  Audit / finding severity tokens compared as strings.

  Attributes:
    FAIL: A blocking finding; aggregate level escalates to FAIL.
    WARN: A non-blocking advisory finding.
    PASS: A clean check with no issues.
    INFO: An informational, non-severity finding.
  """

  # A blocking finding; aggregate level escalates to FAIL.
  FAIL = "FAIL"
  # A non-blocking advisory finding.
  WARN = "WARN"
  # A clean check with no issues.
  PASS = "PASS"
  # An informational, non-severity finding.
  INFO = "INFO"


# ----------------------------------------------------------------------------------------
class Phase:
  """
  Writer-phase value tokens compared as strings.

  Attributes:
    MAIN: The opening main-writer phase.
    SECTION: The per-section writer phase.
    MECHANICAL: The mechanical-edit phase.
    FINALIZE: The finalize phase.
    HISTORY: The historian phase.
    HISTORY_APPEND: The `Doc-Review-Phase` trailer value for an appended history entry.
    HISTORY_NOOP: The `Doc-Review-Phase` trailer value for a history no-op placeholder.
    INITIAL: The `Doc-Review-Phase` trailer value for a `lazy-review.submit` bootstrap commit.
  """

  # The opening main-writer phase.
  MAIN = "main"
  # The per-section writer phase.
  SECTION = "section"
  # The mechanical-edit phase.
  MECHANICAL = "mechanical"
  # The finalize phase.
  FINALIZE = "finalize"
  # The historian phase.
  HISTORY = "history"
  # The `Doc-Review-Phase` trailer value for an appended history entry.
  HISTORY_APPEND = "history:append"
  # The `Doc-Review-Phase` trailer value for a history no-op placeholder.
  HISTORY_NOOP = "history:noop"
  # The `Doc-Review-Phase` trailer value for a `lazy-review.submit` bootstrap commit.
  INITIAL = "initial"


# ----------------------------------------------------------------------------------------
class Outcome:
  """
  Outcome / transient-state value tokens compared as strings.

  Attributes:
    SKIP: An iteration that did no work.
    MISSING: A referenced artifact that was absent.
    EMPTY: A present-but-empty artifact.
    NOOP: A no-operation result.
    CONCERNS: The outstanding-concerns decision state.
    CONSUMED: A job whose result has been consumed.
    REPAIR: The history-repair action.
    EDITED: A writer outcome that produced edited content.
    SUMMARIZED: A historian outcome that produced a summary entry.
    ERROR: An outcome indicating the agent reported an error.
  """

  # An iteration that did no work.
  SKIP = "skip"
  # A referenced artifact that was absent.
  MISSING = "missing"
  # A present-but-empty artifact.
  EMPTY = "empty"
  # A no-operation result.
  NOOP = "noop"
  # The outstanding-concerns decision state.
  CONCERNS = "concerns"
  # A job whose result has been consumed.
  CONSUMED = "CONSUMED"
  # The history-repair action.
  REPAIR = "repair"
  # A writer outcome that produced edited content.
  EDITED = "edited"
  # A historian outcome that produced a summary entry.
  SUMMARIZED = "summarized"
  # An outcome indicating the agent reported an error.
  ERROR = "error"


# ----------------------------------------------------------------------------------------
class JobKey:
  """
  Record / payload / config dict-key names compared as strings.

  Attributes:
    NAME: A writer / expert name field.
    EXPERTS: The experts catalog / group block.
    ROUTINES: The routine registry block.
    ERROR: An error-message field.
    COMMIT_SHA: A commit-SHA field.
    FILE: A file-path field.
    OUTCOME: A job-outcome field.
    RESULT: A result-payload field.
    PLAN_VERDICT: The response field a report's main writer gives its plan verdict in.
    VALIDATION_VERDICT: The response field a validator gives its verdict on whose document must change in.
    MAY_FIX_SOURCE: The request field telling a validator it may ask for its own document to be fixed.
    STATUS: A status field.
    EMAIL: A git-author email field.
    EDIT_MARKER_STYLE: The configured edit-marker style key.
    WATCH_ROOT: The folder whose commits the coordinator's git-watch hears about.
    OPERATOR_COMMIT_SHA: The operator's commit-SHA field.
    OPERATOR_SHA_AT_DISPATCH: The snapshot of the operator SHA at dispatch.
    VERSION: A schema-version sentinel key.
    KIND: An action / record kind field.
    INCIDENT: An error-ledger incident key.
    SEVERITY: A finding-severity field.
    AGENT: An expert agent-name field.
    GIT_AUTHOR: An expert git-author block.
    COMMAND: A routine command field.
    HISTORY_ENTRY: A history-entry payload field.
    HISTORY_REMOVED: The response field listing what the writer's edit turned down or took out.
    PAYLOAD: A job-bundle request-payload field.
    SOURCE: A job-bundle source work-file field.
    PARTS: The request field naming the parts of a document split into parts.
    CONTEXT: A request / job-bundle context-file field.
    PATH: A path-entry field inside a source / context / result list item.
    ROOT: A path-entry field naming what a source / context entry's path is relative to.
    DEDUP_KEY: A job-bundle dedup-key field.
    PROTOCOLS: A routine / job-bundle attached-protocols field.
    INHERIT_PROTOCOLS: A job-bundle switch for inheriting the dispatching routine's protocols.
    ROLE: A free-form expert role field.
    MODE: The structural dispatch-mode field of a request.
    ROUND: The request round-number field.
    JOB_ID: A job-directory identifier field.
    JOBS: A pickup-result jobs-list field.
    PICKED_UP: A pickup-result count field.
    RESPONSE: A job response-payload field.
    TIMESTAMP: A job pickup timestamp field.
    REASON: A skip / no-action reason field.
    CATEGORY: An error-category discriminator field.
    MESSAGE: A human-readable message field.
    GROUP: A concern-record writer-group field.
    WRITER: A concern-record / writer-name field.
    POSITION: A section-writer position field.
    WHEN: A validator slot's condition, in plain words, under which the validator is woken.
    FRONTMATTER: A routine-filter / expert frontmatter block.
    ALLOW: A frontmatter-overlay allow-list field.
    REQUIRE: A frontmatter-overlay require-list field.
    CLASSES: The `review.classes` list key.
    REVIEW: The top-level `review` config block key.
    CLASS: A class-entry name field.
    PATHS: A class-entry paths-glob list field.
    REPORT: A class-entry flag marking the class's documents as reports decided by accept or fix.
    SOURCE_VERDICTS: A class-entry flag letting the class's validators ask for their own document to be fixed.
    COORDINATION_RULES: The `review` block key naming the vault-wide coordinator rules file.
    CHECK: An audit-finding check-id field.
    LEVEL: An audit-bundle aggregate-level field.
    FINDINGS: An audit-bundle findings-list field.
    BANNER: A status-record banner-state field.
    OWNERS: A status-record section-owners list field.
    OWNER: A status-record section-owner field.
    SECTION: A status-record / writer section-title field.
    SECTION_ID: A job-request owned-section identifier field.
    ACTIONS: A tick-log actions-list field.
    STATE: A status-callout terminal-state field.
    MARKER: A status-callout callout-marker field.
    TITLE: A status-callout title field.
    BODY_LINES: A status-callout body-lines field.
    META: A dispatcher-context frontmatter-meta field.
    TEXT: A dispatcher-context full-text field.
    BODY: A dispatcher-context body field.
    SECTION_H1_TITLE: A concern-record section-title field.
    CONTENT: A concern-record section-content field.
    EXPERT: A job-bundle / summary expert-name field.
    WAITING_CONTEXT: A barrier-result waiting-banner-context field.
    TO_DISPATCH: A barrier-result writers-to-dispatch field.
    OPEN: A barrier-result open-in-flight flag field.
    READY: A barrier-result ready-to-collect flag field.
    RESET: A barrier-result operator-reset-pending flag field.
    CLASS_CFG: A dispatcher-context resolved-review-class field.
    HISTORY: A dispatcher-context commit-history-records field.
    APPROVED: A dispatcher-context whole-document-approved flag field.
    LAST_COMMIT_IS_HUMAN: A dispatcher-context operator-commit-detect flag field.
    TARGET_FILE: The per-job request target-file marker field.
    REVIEW_JOB: The per-job request mark that only the review plugin's own dispatch sets.
    LANDING: The coordinator-job request field carrying the landing already made and committed for the wake.
    WRITER_COMMIT_TIMESTAMP: The per-job dispatch-time writer-commit timestamp field.
    FILE_SNAPSHOT_HASH: The per-job dispatch-time file-content snapshot-hash field.
    DEDUP_TRACKER: The per-job dispatch-dedup tracker key field.
    AUTORUN_MAX_CYCLES: The review-class config key capping the autorun cycles.
    DOC_DOCTOR: The `review.doc_doctor` repair-expert config key.
    FOUND: The `lookup-expert` hit-flag response field.
    ENTRY: The `lookup-expert` expert-entry response field.
    HISTORY_KICK: A tick-summary historian-kick result field.
    HISTORY_KICK_ERROR: A tick-summary historian-kick error field.
    DISPATCH_ERRORS: A barrier-dispatch summary errors-list field.
    DISPATCHED: A barrier-dispatch summary dispatched-writers field.
    NEW_REVIEW_ROUND: A post-main-cleanup summary new-round field.
    CLEANUP_COMMIT_SHA: A post-main-cleanup summary commit-sha field.
    OWNERSHIP_VIOLATION: A reapply summary ownership-violation field.
    WRITER_COMMIT_SHA: A history-request payload writer-commit-sha field.
    REPAIRED_HISTORY_SECTION: A historian-response repaired-section field.
    SECTION_COMMITS: A barrier-collect summary section-commits field.
    NEW_VALIDATION_ROUND: A validator-barrier summary new-validation-round field.
    HISTORY_PICKUP: A consume-pass summary history-pickup field.
    CONTEXT_FROM_FRONTMATTER: A class-config frontmatter-key-list field for job-context resolution.
    CONTEXT_FROM_VERBS: A class-config CLI-verb-list field for computed job context.
    WARNINGS: A tick-summary non-fatal-warnings-list field.
  """

  # A writer / expert name field.
  NAME = "name"
  # The experts catalog / group block.
  EXPERTS = "experts"
  # The routine registry block.
  ROUTINES = "routines"
  # An error-message field.
  ERROR = "error"
  # A commit-SHA field.
  COMMIT_SHA = "commit_sha"
  # A file-path field.
  FILE = "file"
  # A job-outcome field.
  OUTCOME = "outcome"
  # A result-payload field.
  RESULT = "result"
  # The response field a report's main writer gives its plan verdict in.
  PLAN_VERDICT = "plan_verdict"
  # The response field a validator gives its verdict on whose document must change in.
  VALIDATION_VERDICT = "validation_verdict"
  # The request field telling a validator it may ask for its own document to be fixed.
  MAY_FIX_SOURCE = "may_fix_source"
  # A status field.
  STATUS = "status"
  # A git-author email field.
  EMAIL = "email"
  # The configured edit-marker style key.
  EDIT_MARKER_STYLE = "edit_marker_style"
  # The folder whose commits the coordinator's git-watch hears about.
  WATCH_ROOT = "watch_root"
  # The operator's commit-SHA field.
  OPERATOR_COMMIT_SHA = "operator_commit_sha"
  # The snapshot of the operator SHA at dispatch.
  OPERATOR_SHA_AT_DISPATCH = "_operator_sha_at_dispatch"
  # A schema-version sentinel key.
  VERSION = "_version"
  # An action / record kind field.
  KIND = "kind"
  # An error-ledger incident key.
  INCIDENT = "incident"
  # A finding-severity field.
  SEVERITY = "severity"
  # An expert agent-name field.
  AGENT = "agent"
  # An expert git-author block.
  GIT_AUTHOR = "git_author"
  # A routine command field.
  COMMAND = "command"
  # A history-entry payload field.
  HISTORY_ENTRY = "history_entry"
  # The response field listing what the writer's edit turned down or took out.
  HISTORY_REMOVED = "history_removed"
  # A job-bundle request-payload field.
  PAYLOAD = "payload"
  # A job-bundle source work-file field.
  SOURCE = "source"
  # The request field naming the parts of a document split into parts.
  PARTS = "parts"
  # A request / job-bundle context-file field.
  CONTEXT = "context"
  # A path-entry field inside a source / context / result list item.
  PATH = "path"
  # A path-entry field naming what a source / context entry's path is relative to.
  ROOT = "root"
  # A job-bundle dedup-key field.
  DEDUP_KEY = "dedup_key"
  # A routine / job-bundle attached-protocols field.
  PROTOCOLS = "protocols"
  # A job-bundle switch for inheriting the dispatching routine's protocols.
  INHERIT_PROTOCOLS = "inherit_protocols"
  # A free-form expert role field.
  ROLE = "role"
  # The structural dispatch-mode field of a request.
  MODE = "mode"
  # The request round-number field.
  ROUND = "round"
  # A job-directory identifier field.
  JOB_ID = "job_id"
  # A pickup-result jobs-list field.
  JOBS = "jobs"
  # A pickup-result count field.
  PICKED_UP = "picked_up"
  # A job response-payload field.
  RESPONSE = "response"
  # A job pickup timestamp field.
  TIMESTAMP = "timestamp"
  # A skip / no-action reason field.
  REASON = "reason"
  # An error-category discriminator field.
  CATEGORY = "category"
  # A human-readable message field.
  MESSAGE = "message"
  # A concern-record writer-group field.
  GROUP = "group"
  # A concern-record / writer-name field.
  WRITER = "writer"
  # A section-writer position field.
  POSITION = "position"
  # A validator slot's condition, in plain words, under which the validator is woken.
  WHEN = "when"
  # A routine-filter / expert frontmatter block.
  FRONTMATTER = "frontmatter"
  # A frontmatter-overlay allow-list field.
  ALLOW = "allow"
  # A frontmatter-overlay require-list field.
  REQUIRE = "require"
  # The `review.classes` list key.
  CLASSES = "classes"
  # The top-level `review` config block key.
  REVIEW = "review"
  # A class-entry name field.
  CLASS = "class"
  # A class-entry paths-glob list field.
  PATHS = "paths"
  # A class-entry flag marking the class's documents as reports decided by accept or fix.
  REPORT = "report"
  # A class-entry flag letting the class's validators ask for their own document to be fixed.
  SOURCE_VERDICTS = "source_verdicts"
  # The `review` block key naming the vault-wide coordinator rules file.
  COORDINATION_RULES = "coordination_rules"
  # An audit-finding check-id field.
  CHECK = "check"
  # An audit-bundle aggregate-level field.
  LEVEL = "level"
  # An audit-bundle findings-list field.
  FINDINGS = "findings"
  # A status-record banner-state field.
  BANNER = "banner"
  # A status-record section-owners list field.
  OWNERS = "owners"
  # A status-record section-owner field.
  OWNER = "owner"
  # A status-record / writer section-title field.
  SECTION = "section"
  # A job-request owned-section identifier field.
  SECTION_ID = "section_id"
  # A tick-log actions-list field.
  ACTIONS = "actions"
  # A status-callout terminal-state field.
  STATE = "state"
  # A status-callout callout-marker field.
  MARKER = "marker"
  # A status-callout title field.
  TITLE = "title"
  # A status-callout body-lines field.
  BODY_LINES = "body_lines"
  # A dispatcher-context frontmatter-meta field.
  META = "meta"
  # A dispatcher-context full-text field.
  TEXT = "text"
  # A dispatcher-context body field.
  BODY = "body"
  # A concern-record section-title field.
  SECTION_H1_TITLE = "section_h1_title"
  # A concern-record section-content field.
  CONTENT = "content"
  # A job-bundle / summary expert-name field.
  EXPERT = "expert"
  # A barrier-result waiting-banner-context field.
  WAITING_CONTEXT = "waiting_context"
  # A barrier-result writers-to-dispatch field.
  TO_DISPATCH = "to_dispatch"
  # A barrier-result open-in-flight flag field.
  OPEN = "open"
  # A barrier-result ready-to-collect flag field.
  READY = "ready"
  # A barrier-result operator-reset-pending flag field.
  RESET = "reset"
  # A dispatcher-context resolved-review-class field.
  CLASS_CFG = "class_cfg"
  # A dispatcher-context commit-history-records field.
  HISTORY = "history"
  # A dispatcher-context whole-document-approved flag field.
  APPROVED = "approved"
  # A dispatcher-context operator-commit-detect flag field.
  LAST_COMMIT_IS_HUMAN = "last_commit_is_human"
  # The per-job request target-file marker field.
  TARGET_FILE = "_target_file"
  # The per-job request mark that only the review plugin's own dispatch sets.
  REVIEW_JOB = "_review_job"
  # The coordinator-job request field carrying the landing already made and committed for the wake.
  LANDING = "landing"
  # The per-job dispatch-time writer-commit timestamp field.
  WRITER_COMMIT_TIMESTAMP = "_writer_commit_timestamp"
  # The per-job dispatch-time file-content snapshot-hash field.
  FILE_SNAPSHOT_HASH = "_file_snapshot_hash"
  # The per-job dispatch-dedup tracker key field.
  DEDUP_TRACKER = "_dedup_key"
  # The review-class config key capping the autorun cycles.
  AUTORUN_MAX_CYCLES = "autorun_max_cycles"
  # The `review.doc_doctor` repair-expert config key.
  DOC_DOCTOR = "doc_doctor"
  # The `lookup-expert` hit-flag response field.
  FOUND = "found"
  # The `lookup-expert` expert-entry response field.
  ENTRY = "entry"
  # A tick-summary historian-kick result field.
  HISTORY_KICK = "history_kick"
  # A tick-summary historian-kick error field.
  HISTORY_KICK_ERROR = "history_kick_error"
  # A barrier-dispatch summary errors-list field.
  DISPATCH_ERRORS = "dispatch_errors"
  # A barrier-dispatch summary dispatched-writers field.
  DISPATCHED = "dispatched"
  # A post-main-cleanup summary new-round field.
  NEW_REVIEW_ROUND = "new_review_round"
  # A post-main-cleanup summary commit-sha field.
  CLEANUP_COMMIT_SHA = "cleanup_commit_sha"
  # A reapply summary ownership-violation field.
  OWNERSHIP_VIOLATION = "ownership_violation"
  # A history-request payload writer-commit-sha field.
  WRITER_COMMIT_SHA = "_writer_commit_sha"
  # A historian-response repaired-section field.
  REPAIRED_HISTORY_SECTION = "repaired_history_section"
  # A barrier-collect summary section-commits field.
  SECTION_COMMITS = "section_commits"
  # A validator-barrier summary new-validation-round field.
  NEW_VALIDATION_ROUND = "new_validation_round"
  # A consume-pass summary history-pickup field.
  HISTORY_PICKUP = "history_pickup"
  # A class-config frontmatter-key-list field for job-context resolution.
  CONTEXT_FROM_FRONTMATTER = "context_from_frontmatter"
  # A class-config CLI-verb-list field for computed job context.
  CONTEXT_FROM_VERBS = "context_from_verbs"
  # A tick-summary non-fatal-warnings-list field.
  WARNINGS = "warnings"


# ----------------------------------------------------------------------------------------
class Tag:
  """
  Obsidian tag prefixes compared as string prefixes.

  Attributes:
    EXPERT_PREFIX: The ownership-tag prefix `#expert/`.
    REVIEW_PREFIX: The system-callout tag prefix `#review/`.
    PROTECTED_PREFIX: The cross-plugin persistent-owner tag prefix `#protected/`.
    LOG: The ownership tag of the `# Review log` section, which lives while the review runs.
    HISTORY: The persistent ownership tag of the `# History` section.
    STATUS_PREFIX: The terminal status-callout tag prefix `#status/`.
    SEND_BACK: The tag a producer's task line carries to offer its problem for sending back.
    DISCUSSION: The tag that opens a report's discussion block, the main writer's H1 section.
  """

  # The ownership-tag prefix `#expert/`.
  EXPERT_PREFIX = "#expert/"
  # The system-callout tag prefix `#review/`.
  REVIEW_PREFIX = "#review/"
  # The cross-plugin persistent-owner tag prefix `#protected/`.
  PROTECTED_PREFIX = "#protected/"
  # The ownership tag of the `# Review log` section, which lives while the review runs.
  LOG = "#protected/review/log"
  # The persistent ownership tag of the `# History` section.
  HISTORY = "#protected/review/history"
  # The terminal status-callout tag prefix `#status/`.
  STATUS_PREFIX = "#status/"
  # The tag a producer's task line carries to offer its problem for sending back.
  SEND_BACK = "#review/send-back"
  # The tag that opens a report's discussion block, the main writer's H1 section.
  DISCUSSION = "#review/discussion"


# ----------------------------------------------------------------------------------------
class JobFile:
  """
  Job-dir filenames and subdirectory names.

  Attributes:
    REQUEST: The per-job request payload filename.
    RESPONSE: The per-job response payload filename.
    EXPERTS_DIR: The per-repo experts root directory name.
    JOBS_DIR: The job-queue subdirectory name.
    DEAD: The job-dir terminal-failure marker filename.
    DONE: The job-dir completion marker filename.
    CANCELLED: The job-dir cancellation marker filename.
    CONFIG: The core job manifest filename beside the request.
  """

  # The per-job request payload filename.
  REQUEST = "request.json"
  # The per-job response payload filename.
  RESPONSE = "response.json"
  # The per-repo experts root directory name.
  EXPERTS_DIR = ".experts"
  # The job-queue subdirectory name.
  JOBS_DIR = ".jobs"
  # The job-dir terminal-failure marker filename.
  DEAD = "DEAD"
  # The job-dir completion marker filename.
  DONE = "DONE"
  # The job-dir cancellation marker filename.
  CANCELLED = "CANCELLED"
  # The core job manifest filename beside the request.
  CONFIG = "config.json"


# ----------------------------------------------------------------------------------------
class ReviewProtocol:
  """
  Protocol references the review plugin attaches to the jobs it dispatches.

  A review job carries one or more of these references. They only select what the job reads and never mark the job
  as review's.

  Attributes:
    DOC_REVIEW: The writer's wire contract, attached to every writer job.
    COORDINATION_PLAYBOOK: The coordinator's common playbook, attached to every coordinator job.
    ENTRY_PLAYBOOK: The playbook slice for a review-entry wake, attached beside the common playbook.
    COMMANDS_PLAYBOOK: The playbook slice for a command wake, attached beside the common playbook.
    LANDING_PLAYBOOK: The playbook slice for a wake that carries a landing, attached beside the playbooks of the
      wake's trigger.
    DISPATCHER_CALLOUTS: The core markdown part of the operator <-> dispatcher channel, attached to every coordinator
      job.
    EDIT_MARKERS: The core edit-marker rules common to every style, attached to every main-writer job.
    EDIT_MARKERS_STYLE: The format string of the core part holding one style's edit-marker shape, filled with the
      style and attached to every main-writer job.
  """

  # The writer's wire contract, attached to every writer job.
  DOC_REVIEW = "lazycortex-review:lazy-review.doc-review-protocol"
  # The coordinator's common playbook, attached to every coordinator job.
  COORDINATION_PLAYBOOK = "lazycortex-review:lazy-review.coordination-playbook"
  # The playbook slice for a review-entry wake, attached beside the common playbook.
  ENTRY_PLAYBOOK = "lazycortex-review:lazy-review.entry-playbook"
  # The playbook slice for a command wake, attached beside the common playbook.
  COMMANDS_PLAYBOOK = "lazycortex-review:lazy-review.commands-playbook"
  # The playbook slice for a wake that carries a landing, attached beside the playbooks of the wake's trigger.
  LANDING_PLAYBOOK = "lazycortex-review:lazy-review.landing-playbook"
  # The core markdown part of the operator <-> dispatcher channel, attached to every coordinator job.
  DISPATCHER_CALLOUTS = "lazycortex-core:lazy-core.markdown-dispatcher-callouts"
  # The core edit-marker rules common to every style, attached to every main-writer job.
  EDIT_MARKERS = "lazycortex-core:lazy-core.markdown-edit-markers"
  # The per-style edit-marker shape a main-writer job carries, filled with the job's style.
  EDIT_MARKERS_STYLE = "lazycortex-core:lazy-core.markdown-edit-markers-{style}"


# ----------------------------------------------------------------------------------------
class JobStatus:
  """
  Job-lifecycle status value tokens compared as strings.

  Attributes:
    PENDING: A job that has been queued but not yet picked up.
    DISPATCHED: A job that has been handed to the runtime for execution.
    DONE: A job that completed and whose result is available.
    DEAD: A job that terminated in failure.
    CANCELLED: A job that was cancelled before completing.
  """

  # A job that has been queued but not yet picked up.
  PENDING = "pending"
  # A job that has been handed to the runtime for execution.
  DISPATCHED = "dispatched"
  # A job that completed and whose result is available.
  DONE = "done"
  # A job that terminated in failure.
  DEAD = "dead"
  # A job that was cancelled before completing.
  CANCELLED = "cancelled"


# ----------------------------------------------------------------------------------------
class Position:
  """
  Section-writer placement value tokens compared as strings.

  Attributes:
    TOP: The owned section is placed before the operator's free body.
    BOTTOM: The owned section is placed after the operator's free body.
  """

  # The owned section is placed before the operator's free body.
  TOP = "top"
  # The owned section is placed after the operator's free body.
  BOTTOM = "bottom"


# ----------------------------------------------------------------------------------------
class Bucket:
  """
  Writer-group / barrier-phase value tokens compared as strings.

  These name the structural classification of a writer (the config umbrella it sits under) and
  the post-approve barrier phase the document is in. Distinct from `Phase` (pipeline phase) and
  `Outcome` (per-job result).

  Attributes:
    VALIDATION: The validation-umbrella writer group key.
    TERMINAL: The terminal-umbrella writer group key.
    VALIDATORS: The validator barrier phase / waiting-context label.
    TERMINALS: The terminal barrier phase / waiting-context label.
    WRITER: The main-writer waiting-context label.
    AWAITING_OPERATOR: The post-main-round `review_phase` awaiting an operator gesture.
  """

  # The validation-umbrella writer group key.
  VALIDATION = "validation"
  # The terminal-umbrella writer group key.
  TERMINAL = "terminal"
  # The validator barrier phase / waiting-context label.
  VALIDATORS = "validators"
  # The terminal barrier phase / waiting-context label.
  TERMINALS = "terminals"
  # The main-writer waiting-context label.
  WRITER = "writer"
  # The post-main-round `review_phase` awaiting an operator gesture.
  AWAITING_OPERATOR = "awaiting-operator"


# ----------------------------------------------------------------------------------------
class ResultValue:
  """
  Terminal `review_result` apply-gate discriminator value tokens compared as strings.

  Attributes:
    APPROVED: The document was approved and finalized cleanly.
    APPROVED_WITH_CONCERNS: The document was finalized with outstanding concerns accepted.
    SENT_BACK: The cycle ended without approval, the operator's ticked problems handed back to the producer.
    SENT_TO_PLAN: A report's review ended by fix-by-remarks whose verdict asked for a new plan.
    SENT_TO_SOURCE: The review ended because a validator asked for its own document to be fixed.
  """

  # The document was approved and finalized cleanly.
  APPROVED = "approved"
  # The document was finalized with outstanding concerns accepted.
  APPROVED_WITH_CONCERNS = "approved-with-concerns"
  # The cycle ended without approval, the operator's ticked problems handed back to the producer.
  SENT_BACK = "sent-back"
  # A report's review ended by fix-by-remarks whose verdict asked for a new plan.
  SENT_TO_PLAN = "sent-to-plan"
  # The review ended because a validator asked for its own document to be fixed.
  SENT_TO_SOURCE = "sent-to-source"


# ----------------------------------------------------------------------------------------
class CommitterKind:
  """
  Last-contentful-commit author classification value tokens compared as strings.

  Attributes:
    HUMAN: An operator commit (no `Doc-Review-Phase` trailer, non-bot identity).
    EXPERT: A writer commit carrying a `Doc-Review-Phase` trailer.
    FINAL: A finalize commit.
    BOT: A mechanical / historian bot commit.
  """

  # An operator commit (no `Doc-Review-Phase` trailer, non-bot identity).
  HUMAN = "human"
  # A writer commit carrying a `Doc-Review-Phase` trailer.
  EXPERT = "expert"
  # A finalize commit.
  FINAL = "final"
  # A mechanical / historian bot commit.
  BOT = "bot"


# ----------------------------------------------------------------------------------------
class Trailer:
  """
  Git commit-trailer key names compared as strings.

  Attributes:
    PHASE: The `Doc-Review-Phase` trailer key carried by every review-loop commit.
    WATCH: The `Lazy-Watch` trailer key; the value `skip` marks a commit no watch routine reacts to.
    WATCH_SKIP: The `Lazy-Watch` trailer value, compared case-insensitively, that exempts a commit.
  """

  # The `Doc-Review-Phase` trailer key carried by every review-loop commit.
  PHASE = "Doc-Review-Phase"

  # The `Lazy-Watch` trailer key; the value `skip` marks a commit no watch routine reacts to.
  WATCH = "Lazy-Watch"

  # The `Lazy-Watch` trailer value (compared case-insensitively) that exempts a commit.
  WATCH_SKIP = "skip"


# ----------------------------------------------------------------------------------------
class Style:
  """
  Edit-marker annotation-style value tokens compared as strings.

  Attributes:
    SIMPLE: The default edit-marker style assumed when no `review.edit_marker_style` is configured.
  """

  # The default edit-marker style assumed when no `review.edit_marker_style` is configured.
  SIMPLE = "simple"


# ----------------------------------------------------------------------------------------
class Paths:
  """
  Repo-relative filesystem path components compared as strings.

  Attributes:
    CLAUDE_DIR: The per-repo `.claude` configuration directory name.
    SETTINGS_FILE: The `lazy.settings.json` configuration filename.
    BIN_DIR: The plugin `bin` directory name used for CLI binary resolution.
    RUNTIME_DIR: The per-repo gitignored runtime-state directory name.
    JOBS_SIDECAR: The job-marker sidecar filename inside `RUNTIME_DIR`.
    ORPHANS_SIDECAR: The filename inside `RUNTIME_DIR` of the orphan review jobs already reported.
    CONTINUATIONS_LOG: The repo-relative directory of the journal of the postman's continuation decisions.
  """

  # The per-repo `.claude` configuration directory name.
  CLAUDE_DIR = ".claude"
  # The `lazy.settings.json` configuration filename.
  SETTINGS_FILE = "lazy.settings.json"
  # The plugin `bin` directory name used for CLI binary resolution.
  BIN_DIR = "bin"
  # The per-repo gitignored runtime-state directory name.
  RUNTIME_DIR = ".runtime"
  # The job-marker sidecar filename inside `RUNTIME_DIR`.
  JOBS_SIDECAR = "lazy-review.jobs.json"
  # The filename inside `RUNTIME_DIR` of the orphan review jobs already reported.
  ORPHANS_SIDECAR = "lazy-review.orphans.json"
  # The repo-relative directory of the journal of continuation decisions.
  CONTINUATIONS_LOG = ".logs/lazy-review/continuations"


# ----------------------------------------------------------------------------------------
class EnvVar:
  """
  Environment-variable names compared as strings.

  Attributes:
    LAZY_REPO_ROOT: The expert-runtime repo-root environment variable.
    PLUGIN_DIRS: The path-separated list of plugin source trees the runtime daemon exports to its subprocesses.
    ROUTINE_TIMEOUT: The seconds a routine's worker may run before the runtime daemon stops it.
  """

  # The expert-runtime repo-root environment variable.
  LAZY_REPO_ROOT = "LAZY_REPO_ROOT"

  # The path-separated list of plugin source trees the runtime daemon exports to its subprocesses.
  PLUGIN_DIRS = "LAZYCORTEX_PLUGIN_DIRS"

  # The seconds a routine's worker may run before the runtime daemon stops it.
  ROUTINE_TIMEOUT = "LAZY_ROUTINE_TIMEOUT_SEC"


# ----------------------------------------------------------------------------------------
class Plugin:
  """
  Sibling-plugin identifier value tokens compared as strings.

  Attributes:
    CORE: The `lazycortex-core` plugin name used for CLI / cache binary resolution.
  """

  # The `lazycortex-core` plugin name used for CLI / cache binary resolution.
  CORE = "lazycortex-core"


# ----------------------------------------------------------------------------------------
class CoreCommand:
  """
  `lazycortex-core` CLI subcommand value tokens compared as strings.

  Attributes:
    DISPATCH_JOB: Queue a new expert job.
    LOOKUP_EXPERT: Resolve an expert entry by name.
    COLLECT_JOB: Collect a completed job's result.
    CONSUME_JOB: Mark a collected job consumed.
    RESOLVE_LANGUAGE: Resolve the repository's configured language.
    SETTINGS_GET: Read one settings section.
    GUIDELINES_RESOLVE: Resolve the guideline files one job role reads.
  """

  # Queue a new expert job.
  DISPATCH_JOB = "dispatch-job"
  # Resolve an expert entry by name.
  LOOKUP_EXPERT = "lookup-expert"
  # Collect a completed job's result.
  COLLECT_JOB = "collect-job"
  # Mark a collected job consumed.
  CONSUME_JOB = "consume-job"
  # Resolve the repository's configured language.
  RESOLVE_LANGUAGE = "resolve-language"
  # Read one settings section.
  SETTINGS_GET = "settings-get"
  # Resolve the guideline files one job role reads.
  GUIDELINES_RESOLVE = "guidelines-resolve"


# ----------------------------------------------------------------------------------------
class Role:
  """
  Expert role / name value tokens compared as strings.

  Attributes:
    HISTORIAN: The history-writer expert role.
    DOC_DOCTOR: The structural-repair expert default name.
  """

  # The history-writer expert role.
  HISTORIAN = "historian"
  # The structural-repair expert default name.
  DOC_DOCTOR = "doc_doctor"


# ----------------------------------------------------------------------------------------
class ErrorCause:
  """
  Error-ledger `cause` value tokens compared as strings.

  Attributes:
    LOGICAL: A writer logical-error cause (the writer cannot proceed on the section).
  """

  # A writer logical-error cause (the writer cannot proceed on the section).
  LOGICAL = "logical"


# ----------------------------------------------------------------------------------------
class PluginErrorCause:
  """
  Stable `--cause` tokens the review plugin reports to the core error ledger.

  Attributes:
    CONTINUATION_JOURNAL_UNWRITTEN: The journal of continuation decisions could not be written; the decision went on.
    CONTINUATION_FAILED: The mechanical continuation after finished jobs raised; the coordinator took the turn.
    OPERATOR_MOVE_FAILED: The mechanical move after an operator edit raised; the coordinator took the turn.
    SETTLE_FAILED: The settle offered a wake raised; the coordinator took the turn.
    DOCUMENT_UNREADABLE: A tracked document could not be read or parsed, so the sanitizer could not judge it.
    DISPATCH_COMMIT_UNREAD: A main writer was dispatched without the document's newest commit, because its history
      could not be read.
    BUNDLE_UNREADABLE: A finished job bundle's files could not be read; the bundle was left for a later pass.
    BUNDLE_UNUSABLE: A finished job bundle could not be tied to a document; the bundle was stepped over.
    QUEUE_FOLDER_UNREADABLE: A folder of the job queue could not be listed; its bundles were stepped over.
  """

  # The journal of continuation decisions could not be written; the decision went on.
  CONTINUATION_JOURNAL_UNWRITTEN = "continuation-journal-unwritten"
  # The mechanical continuation after finished jobs raised; the coordinator took the turn.
  CONTINUATION_FAILED = "continuation-failed"
  # The mechanical move after an operator edit raised; the coordinator took the turn.
  OPERATOR_MOVE_FAILED = "operator-move-failed"
  # The settle offered a wake raised; the coordinator took the turn.
  SETTLE_FAILED = "settle-failed"
  # A tracked document could not be read or parsed, so the sanitizer could not judge it.
  DOCUMENT_UNREADABLE = "document-unreadable"
  # A main writer was dispatched without the document's newest commit, because its history could not be read.
  DISPATCH_COMMIT_UNREAD = "dispatch-commit-unread"
  # A finished job bundle's files could not be read; the bundle was left for a later pass.
  BUNDLE_UNREADABLE = "job-bundle-unreadable"
  # A finished job bundle could not be tied to a document; the bundle was stepped over.
  BUNDLE_UNUSABLE = "job-bundle-unusable"
  # A folder of the job queue could not be listed; its bundles were stepped over.
  QUEUE_FOLDER_UNREADABLE = "job-queue-unreadable"


# ----------------------------------------------------------------------------------------
class PluginErrorIncident:
  """
  Stable incident-key families the review plugin reports under; a key is `<family>:<subject>`.

  Attributes:
    CONTINUATION_JOURNAL: The journal of continuation decisions; its one subject is `JOURNAL_SUBJECT`.
    JOURNAL_SUBJECT: The subject of the one journal incident.
    CONTINUATION: The mechanical continuation of one document.
    OPERATOR_MOVE: The mechanical move after an operator edit of one document.
    SETTLE: The settle of one document's wake.
    UNREADABLE: One tracked document the sanitizer could not read.
    DISPATCH_COMMIT: The dispatch commit of one document's main writer.
    BUNDLE: One finished job bundle whose files could not be read.
    BUNDLE_UNUSABLE: One finished job bundle that could not be tied to a document.
    BUNDLE_RESPONSE: One finished job bundle whose answer, results or attachments the landing could not read.
    QUEUE_FOLDER: One folder of the job queue that could not be listed.
  """

  # The journal of continuation decisions; its one subject is `JOURNAL_SUBJECT`.
  CONTINUATION_JOURNAL = "review-journal"
  # The subject of the one journal incident.
  JOURNAL_SUBJECT = "continuations"
  # The mechanical continuation of one document.
  CONTINUATION = "review-continuation"
  # The mechanical move after an operator edit of one document.
  OPERATOR_MOVE = "review-operator-move"
  # The settle of one document's wake.
  SETTLE = "review-settle"
  # One tracked document the sanitizer could not read.
  UNREADABLE = "review-unreadable"
  # The dispatch commit of one document's main writer.
  DISPATCH_COMMIT = "review-dispatch-commit"
  # One finished job bundle whose files could not be read.
  BUNDLE = "review-bundle"
  # One finished job bundle that could not be tied to a document.
  BUNDLE_UNUSABLE = "review-bundle-unusable"
  # One finished job bundle whose answer, results or attachments the landing could not read.
  BUNDLE_RESPONSE = "review-bundle-response"
  # One folder of the job queue that could not be listed.
  QUEUE_FOLDER = "review-queue"


# ----------------------------------------------------------------------------------------
class Kind:
  """
  Request-bundle `kind` value tokens compared as strings.

  Attributes:
    REVIEW: The review-loop request kind.
  """

  # The review-loop request kind.
  REVIEW = "review"


# ----------------------------------------------------------------------------------------
class BotIdentity:
  """
  The review-bot git-author identity value tokens compared as strings.

  Attributes:
    NAME: The mechanical-commit author name.
    EMAIL: The mechanical-commit author email fallback.
    COORDINATOR_EMAIL: The coordinator's shipped author email, used when its settings entry is incomplete.
    OWN_EMAILS: Every identity the plugin's own code commits under.
  """

  # The mechanical-commit author name.
  NAME = "lazy-review"
  # The mechanical-commit author email fallback.
  EMAIL = "lazy-review@bot.invalid"
  # The coordinator's shipped author email, used when its settings entry carries no complete identity.
  COORDINATOR_EMAIL = "review.coordinator@bot.invalid"
  # Every identity the plugin's own code commits under; each counts as the review system whatever the settings say.
  OWN_EMAILS = frozenset({ EMAIL, COORDINATOR_EMAIL })
