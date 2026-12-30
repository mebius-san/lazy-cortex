"""
Shared vocabulary of the plugin: frontmatter keys, value tokens, and related literals used across its workers.

Defining each literal once here means a mistyped name surfaces as an `AttributeError` at import time rather than as
silent state corruption in a running worker.

The containers below hold plain `str` constants, not enums, so `value == Container.X` stays a string comparison and
parsed strings keep matching. The exceptions are `LangId`, `VersionSchemeKind`, `MemberBuildState` and
`BuildOutcomeKind`, `StrEnum` classes whose members still compare equal to the plain strings.
"""
from __future__ import annotations

from enum import StrEnum

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class LangId(StrEnum):
  """
  The ISO 639-1 codes the specs plugin carries texts in.

  Attributes:
    EN: English — the floor every lookup falls back to.
    RU: Russian.
  """

  EN = "en"
  RU = "ru"


# ----------------------------------------------------------------------------------------
class SpecKey:
  """
  Frontmatter key names shared by the documents of the catalog: the role and the review loop's own fields.

  Attributes:
    ROLE: The `spec_role` discriminator naming what kind of file it is.
    REVIEW_ACTIVE: Whether the file is opted into the review loop.
    REVIEW_ROUND: The current review round counter.
    REVIEW_APPROVED: The whole-document approval flag.
    REVIEW_PHASE: The current review-loop writer phase, seeded by lazycortex-review's
      `start` verb (mirrors `keys.ReviewKey.PHASE`).
    REVIEW_MAIN_DONE: The bracketed list of main writers already run, seeded alongside
      `REVIEW_PHASE` (mirrors `keys.ReviewKey.MAIN_DONE`).
    REVIEW_RESULT: The terminal apply-gate discriminator stamped at finalize.
  """

  # The `spec_role` discriminator naming what kind of file it is.
  ROLE = "spec_role"
  # Whether the file is opted into the review loop.
  REVIEW_ACTIVE = "review_active"
  # The current review round counter.
  REVIEW_ROUND = "review_round"
  # The whole-document approval flag.
  REVIEW_APPROVED = "review_approved"
  # The current review-loop writer phase, seeded by lazycortex-review's `start` verb (mirrors
  # `keys.ReviewKey.PHASE`).
  REVIEW_PHASE = "review_phase"
  # The bracketed list of main writers already run, seeded alongside `REVIEW_PHASE` (mirrors
  # `keys.ReviewKey.MAIN_DONE`).
  REVIEW_MAIN_DONE = "review_main_done"
  # The terminal apply-gate discriminator stamped at finalize.
  REVIEW_RESULT = "review_result"


# ----------------------------------------------------------------------------------------
class ReviewResultValue:
  """
  The `review_result` verdict tokens a finalized review round stamps onto a document.

  Attributes:
    APPROVED: A round that closed with no reviewer concerns.
    APPROVED_WITH_CONCERNS: A round that closed accepted, with concerns recorded alongside it.
    SENT_BACK: A report an operator sent back to its writer; withholds acceptance.
    SENT_TO_PLAN: A report an operator sent back to the plan; withholds acceptance.
    SENT_TO_SOURCE: A plan whose validator sent its own document to be fixed; withholds acceptance.
    ACCEPTED: Both terminal values that count as the document being accepted — a coordinator
      reacting to `SpecKey.REVIEW_RESULT` treats either the same way; only a value outside this
      set (a rejection, or the reopened token) withholds acceptance.
  """

  # A round that closed with no reviewer concerns.
  APPROVED = "approved"
  # A round that closed accepted, with concerns recorded alongside it.
  APPROVED_WITH_CONCERNS = "approved-with-concerns"
  # An operator sent a report back to its writer; not an acceptance. Review's own `ResultValue` carries the same
  # token — duplicated here because specs never imports review's Python.
  SENT_BACK = "sent-back"
  # An operator sent a report back to the plan; not an acceptance. Duplicated from review's `ResultValue` likewise.
  SENT_TO_PLAN = "sent-to-plan"
  # A validator of a plan found the plan right and its own document wrong; not an acceptance. Duplicated from
  # review's `ResultValue` likewise.
  SENT_TO_SOURCE = "sent-to-source"
  # Both terminal values that count as the document being accepted — a coordinator reacting to
  # `SpecKey.REVIEW_RESULT` treats either the same way; only a value outside this set (a rejection, or the reopened
  # token) withholds acceptance.
  ACCEPTED = frozenset({ APPROVED, APPROVED_WITH_CONCERNS })


# ----------------------------------------------------------------------------------------
class SpecValue:
  """
  Frontmatter value tokens written and compared as strings.

  Attributes:
    ROLE_REQUEST: The canonical `spec_role` value for a request file.
    ROLE_STATUS: The `spec_role` value marking an asset's own status folder-note.
    ROLE_PRODUCT: The `spec_role` value marking a product's level note — the folder-note
      owning the product's own system documents.
    ROLE_CATALOG: The `spec_role` value marking the catalog root's level note — the
      folder-note owning the content-root's system documents and its split into products.
  """

  # Domain(spec.lifecycle):
  # # A note's declared role decides which coordinator drives it
  # Every folder-note that participates in automation declares what kind of note it is, and that
  # declaration alone decides which of two coordinating personas acts on it — never its position
  # in the folder tree, never a guess from its content. A note declaring itself a product's own
  # level note or the catalog root's own level note is driven by the persona that owns the whole
  # catalog structure; every other participating note is driven by the persona that owns one
  # asset's own progress. The two personas never both react to the same note, so a role that a
  # note has not declared is a role nothing is watching for it.

  # The canonical `spec_role` value for a request file.
  ROLE_REQUEST = "request"
  # The `spec_role` value marking an asset's own status folder-note.
  ROLE_STATUS = "status"
  # The `spec_role` value marking a product's level note — the folder-note owning the product's own system documents.
  ROLE_PRODUCT = "product"
  # The `spec_role` value marking the catalog root's level note — the folder-note owning the content-root's system
  # documents and its split into products.
  ROLE_CATALOG = "catalog"


# The two roles the catalog coordinator owns; an asset's `ROLE_STATUS` note stays the asset
# coordinator's, so the dispatcher routes on membership here rather than on a per-role branch.
LEVEL_ROLES = frozenset({ SpecValue.ROLE_PRODUCT, SpecValue.ROLE_CATALOG })


# ----------------------------------------------------------------------------------------
class Gate:
  """
  Flat top-level boolean gate key names carried by an asset status folder-note, or — for the
  five level gates — by a product's or the catalog root's own level note.

  `DESIGN_DONE` serves both ladders: the key is the same string on either note, and the note's
  own `spec_role` says which ladder it belongs to.

  Attributes:
    DESIGN_DONE: The design-accepted gate.
    PLAN_DONE: The plan-accepted gate.
    DEVELOP_DONE: The development-complete gate.
    TESTS_PASSING: The tests-passing gate.
    BUILT: A release's built gate — its tests pass and its build is merged, not yet closed.
    RELEASED: The released gate — a release closed, or an asset released, and ready for a downstream consumer.
    SPEC_CANCELLED: The asset-cancelled gate that freezes the ladder: while it is raised every other gate flip is
      refused, and only its own clearing goes through.
    VISION_DONE: The level ladder's vision-accepted gate.
    USE_CASES_DONE: The level ladder's use-cases-accepted gate.
    UI_DESIGN_DONE: The level ladder's ui-design-accepted gate.
    TECH_DONE: The level ladder's tech-accepted gate.
  """

  # Domain(spec.lifecycle):
  # # Derived gates versus the operator's gate
  # A checkpoint closes one of two ways. Every checkpoint but released is derived: it reflects what
  # the documents and the build already show, closes the moment its condition holds and opens again
  # the moment the condition stops holding, with no separate confirmation of its own. On a product's
  # or the catalog's ladder that condition is a document's approval. On a release it is the approved
  # plan, the accepted build report with its branch merged, the accepted green test report, and the
  # merged build after passing tests. Released alone waits for a signal from outside the automation:
  # the operator's closing of the release.

  # The design-accepted gate.
  DESIGN_DONE = "spec_design_done"
  # The plan-accepted gate.
  PLAN_DONE = "spec_plan_done"
  # The development-complete gate.
  DEVELOP_DONE = "spec_develop_done"
  # The tests-passing gate.
  TESTS_PASSING = "spec_tests_passing"
  # A release's built gate — its tests pass and its build is merged, not yet closed.
  BUILT = "spec_built"
  # The released gate — a release closed, or an asset released, and ready for a downstream consumer.
  RELEASED = "spec_released"
  # The asset-cancelled gate that freezes the ladder: while it is raised every other gate flip is refused, and only
  # its own clearing goes through.
  SPEC_CANCELLED = "spec_cancelled"
  # The level ladder's vision-accepted gate.
  VISION_DONE = "spec_vision_done"
  # The level ladder's use-cases-accepted gate.
  USE_CASES_DONE = "spec_use_cases_done"
  # The level ladder's ui-design-accepted gate.
  UI_DESIGN_DONE = "spec_ui_design_done"
  # The level ladder's tech-accepted gate.
  TECH_DONE = "spec_tech_done"


# ----------------------------------------------------------------------------------------
class Stage:
  """
  Per-file `spec_stage` value tokens carried by authored spec docs.

  Attributes:
    EMPTY: A scaffolded but unwritten doc.
    DRAFT: A doc with content awaiting approval.
    APPROVED: An accepted doc.
    REJECTED: A doc turned away.
    CANCELLED: A doc whose work is abandoned.
    DEFERRED: A doc parked out of the automation's reach — no coordinator reacts to it, no gate
      reads it, and `draft` is the only way back out.
  """

  # Domain(spec.lifecycle):
  # # A deferred document is invisible to automation until reclaimed
  # A document can be parked outside the automation's reach at any point in its own approval
  # cycle — nothing reacts to it, and nothing that depends on its acceptance is unblocked by it,
  # for as long as it stays parked. There is exactly one way back: putting the document back into
  # active drafting is what makes it visible again, at which point its approval cycle resumes
  # from that same starting point rather than from wherever it was parked.

  # A scaffolded but unwritten doc.
  EMPTY = "empty"
  # A doc with content awaiting approval.
  DRAFT = "draft"
  # An accepted doc.
  APPROVED = "approved"
  # A doc turned away.
  REJECTED = "rejected"
  # A doc whose work is abandoned.
  CANCELLED = "cancelled"
  # A doc parked out of the automation's reach — no coordinator reacts to it, no gate reads it, and `draft` is the
  # only way back out.
  DEFERRED = "deferred"


# Decision: the asset's paint state is a written key, not a matcher-computed one — `IN_REVIEW`
# lives as `review_active` on a sibling document and `IMPLEMENTATION` / `TESTING` track a job in
# the gitignored runtime sidecar, neither of which an iconize matcher can read from the status
# note it paints.

# ----------------------------------------------------------------------------------------
class AssetState:
  """
  `spec_state` value tokens carried by an asset's status folder-note.

  The key is derived, not recorded: the coordinator writes it on the same wake that rebuilds
  `# Status brief`, and the iconize registry paints the asset folder from it.

  Attributes:
    DRAFT: Design is being written and is not approved yet.
    IN_REVIEW: One of the asset's documents is in the review loop.
    IMPLEMENTATION: An implementation job is in flight, or `spec_develop_done` is still open.
    TESTING: A test run is under way, or `spec_tests_passing` is still open.
    DEFERRED: Every stage-bearing sibling document sits at `spec_stage: deferred` — a parked backlog, not an
      operator anyone is waiting on. Only the stages are judged, ahead of `WAITS_OPERATOR`, whose
      hanging-checkbox condition the parked documents' `Review <doc>` rows would otherwise satisfy.
    WAITS_OPERATOR: A launch checkbox or a `[!question]` callout is hanging; automation stands.
    AWAITING_RELEASE: The start document is approved and no open release carries the asset yet.
    IN_RELEASE: The asset sits in the `spec_includes` of the product's open release.
    DONE: `spec_released` is true.
  """

  # Domain(spec.lifecycle):
  # # One state wins when several conditions hold at once
  # An asset's visible state names the single condition that best describes where it stands
  # right now, chosen by checking a fixed list of conditions in order and stopping at the first
  # one that holds — never by combining several that are true at the same time. A backlog of
  # parked work is called out ahead of a lone operator gesture still hanging, because a whole
  # backlog sitting idle is a different situation from one small thing waiting on a person, even
  # though the second condition's own trigger would otherwise also be satisfied by the same
  # parked work.

  # Design is being written and is not approved yet.
  DRAFT = "draft"
  # One of the asset's documents is in the review loop.
  IN_REVIEW = "in-review"
  # An implementation job is in flight, or `spec_develop_done` is still open.
  IMPLEMENTATION = "implementation"
  # A test run is under way, or `spec_tests_passing` is still open.
  TESTING = "testing"
  # Every stage-bearing sibling document sits at `spec_stage: deferred` — a parked backlog, not an operator anyone
  # is waiting on. Only the stages are judged, ahead of `WAITS_OPERATOR`, whose hanging-checkbox condition the
  # parked documents' `Review <doc>` rows would otherwise satisfy.
  DEFERRED = "deferred"
  # A launch checkbox or a `[!question]` callout is hanging; automation stands.
  WAITS_OPERATOR = "waits-operator"
  # The start document is approved and no open release carries the asset yet.
  AWAITING_RELEASE = "awaiting-release"
  # The asset sits in the `spec_includes` of the product's open release.
  IN_RELEASE = "in-release"
  # `spec_released` is true.
  DONE = "done"


# Every legal `spec_state` value; anything else on a status note is a doctor finding.
ASSET_STATES = frozenset({
    AssetState.DRAFT,
    AssetState.IN_REVIEW,
    AssetState.IMPLEMENTATION,
    AssetState.TESTING,
    AssetState.DEFERRED,
    AssetState.WAITS_OPERATOR,
    AssetState.AWAITING_RELEASE,
    AssetState.IN_RELEASE,
    AssetState.DONE,
})


# Linear precedence order of the level ladder — the order the level documents are written in.
LEVEL_GATE_ORDER = [
    Gate.VISION_DONE,
    Gate.USE_CASES_DONE,
    Gate.DESIGN_DONE,
    Gate.UI_DESIGN_DONE,
    Gate.TECH_DONE,
]

# Every gate a level note carries; the asset ladder's `GATE_ORDER` is a separate set.
LEVEL_GATES = frozenset(LEVEL_GATE_ORDER)

# Linear precedence order — each gate's precondition references the one before it.
GATE_ORDER = [
    Gate.DESIGN_DONE,
    Gate.PLAN_DONE,
    Gate.DEVELOP_DONE,
    Gate.TESTS_PASSING,
    Gate.BUILT,
    Gate.RELEASED,
]

# The full asset ladder: the six rungs plus the cancellation flag that freezes it until it is cleared. A `release`
# note carries all of them; every other asset type is design-only and carries only `spec_design_done`,
# `spec_released` and `spec_cancelled`.
ASSET_GATES = frozenset(GATE_ORDER) | { Gate.SPEC_CANCELLED }

# The four middle rungs of the ladder, which belong to a release alone: a design-only note does not carry them.
# Turning one of them on is refused on every note whose `spec_asset_type` is not `release`, an untyped note
# included; turning one off is never refused, so a note still carrying one can have it cleared.
RELEASE_ONLY_GATES = frozenset({ Gate.PLAN_DONE, Gate.DEVELOP_DONE, Gate.TESTS_PASSING, Gate.BUILT })

# Every gate name the flip primitive accepts at all. A name outside this set is a caller typo,
# refused before the folder-note is touched — `Gate.DESIGN_DONE` is the one member both ladders
# share, and the note's own role decides which of the two it means.
FLIPPABLE_GATES = ASSET_GATES | LEVEL_GATES

# The gates each folder-note role may flip. An asset's status note runs the asset ladder; a
# product's or the catalog root's level note runs the level ladder and nothing else. A role
# absent from this mapping bears no gates at all, so every flip on such a note is refused.
ROLE_GATES = {
    SpecValue.ROLE_STATUS: ASSET_GATES,
    SpecValue.ROLE_PRODUCT: LEVEL_GATES,
    SpecValue.ROLE_CATALOG: LEVEL_GATES,
}


# ----------------------------------------------------------------------------------------
class StageKey:
  """
  Per-file frontmatter keys carried by authored spec docs.

  Attributes:
    STAGE: The `spec_stage` key naming a doc's lifecycle stage.
    CANCELLED_WITH_ASSET: The `spec_cancelled_with_asset` key marking a doc moved to `cancelled` together with its
      asset, so un-cancelling the asset brings back only what the asset took with it.
    REVIEW_STOPPED_WITH_ASSET: The `spec_review_stopped_with_asset` key marking a doc whose review the asset's
      cancellation stopped, so un-cancelling the asset re-opens exactly those reviews.
  """

  # The `spec_stage` key naming a doc's lifecycle stage.
  STAGE = "spec_stage"
  # The `spec_cancelled_with_asset` key marking a doc moved to `cancelled` together with its asset, so un-cancelling
  # the asset brings back only what the asset took with it.
  CANCELLED_WITH_ASSET = "spec_cancelled_with_asset"
  # The `spec_review_stopped_with_asset` key marking a doc whose review the asset's cancellation stopped, so
  # un-cancelling the asset re-opens exactly those reviews.
  REVIEW_STOPPED_WITH_ASSET = "spec_review_stopped_with_asset"


# ----------------------------------------------------------------------------------------
class SiblingDoc:
  """
  Authored sibling-doc filenames, asset-level or product-level.

  Attributes:
    DESIGN: The feature/change design doc (asset-level; also product-level, loose at the
      product root).
    BUG: The bug-layout design-side doc.
    CODE_PLAN: The code-plan sibling doc.
    TEST_PLAN: The test-plan sibling doc.
    TECH: The product-level tech doc, loose at the product root.
    CODE_REPORT: The code-report sibling doc.
    TEST_REPORT: The test-report sibling doc.
    DECISIONS: The append-only decisions-registry sibling doc (asset-level; also
      product-level, loose at the product root). Opt-in and lazily created by the `decide`
      primitive — never scaffolded, never opted into review, and carries no `spec_stage`.
      Never a review-tracked sibling: carrying no `review_result`, it transitions nothing and
      wakes no coordinator, whatever the git-watch filter delivers.
  """

  # The feature/change design doc (asset-level; also product-level, loose at the product root).
  DESIGN = "design.md"
  # The bug-layout design-side doc.
  BUG = "bug.md"
  # The code-plan sibling doc.
  CODE_PLAN = "code-plan.md"
  # The test-plan sibling doc.
  TEST_PLAN = "test-plan.md"
  # The product-level tech doc, loose at the product root.
  TECH = "tech.md"
  # The code-report sibling doc.
  CODE_REPORT = "code-report.md"
  # The test-report sibling doc.
  TEST_REPORT = "test-report.md"
  # The append-only decisions-registry sibling doc (asset-level; also product-level, loose at the product root). Opt-
  # in and lazily created by the `decide` primitive — never scaffolded, never opted into review, and carries no
  # `spec_stage`. Never a review-tracked sibling: carrying no `review_result`, it transitions nothing and wakes no
  # coordinator, whatever the git-watch filter delivers.
  DECISIONS = "decisions.md"


# ----------------------------------------------------------------------------------------
class LevelDoc:
  """
  The system documents a level note owns, paired with their doc types and gates.

  A level note is a product's or the catalog root's own folder-note. Only `VISION` is
  mandatory; the others are opt-in and hang as launch checkboxes once the vision gate
  closes — `USE_CASES` and `UI_DESIGN` on a product root only, `ARCHITECTURE` and `TEST_PLAN` on a
  product root that owns releases. `DESIGN` and `TECH` share their basenames with the product-level
  docs the asset coordinator already reads, and the doc types keep them apart.

  Attributes:
    VISION: The level vision doc.
    USE_CASES: The level use-cases doc.
    DESIGN: The level design doc.
    UI_DESIGN: The level ui-design doc.
    ARCHITECTURE: The product architecture doc — how the product's code is arranged; it closes no level gate.
    TEST_PLAN: The product test-plan doc — the standing instructions for testing the product; it closes no
      level gate.
    TECH: The level tech doc.
    CHAIN: The ladder as `(filename, doc_type, gate)` triples, in writing order; `gate` is `None` for a document
      that closes no gate.
    GATED_CHAIN: The triples of `CHAIN` whose document closes a gate, in the same order.
    BASENAMES: The seven filenames, for deciding whether a changed file is a level document.
  """

  # The level vision doc.
  VISION = "vision.md"
  # The level use-cases doc.
  USE_CASES = "use-cases.md"
  # The level design doc.
  DESIGN = "design.md"
  # The level ui-design doc.
  UI_DESIGN = "ui-design.md"
  # The product architecture doc — how the product's code is arranged; it closes no level gate.
  ARCHITECTURE = "architecture.md"
  # The product test-plan doc — the standing instructions for testing the product; it closes no level gate.
  TEST_PLAN = "test-plan.md"
  # The level tech doc.
  TECH = "tech.md"
  # The ladder as `(filename, doc_type, gate)` triples, in writing order; `gate` is `None` for a document that closes
  # no gate.
  CHAIN = [
      ( VISION, "system-vision", Gate.VISION_DONE ),
      ( USE_CASES, "system-use-cases", Gate.USE_CASES_DONE ),
      ( DESIGN, "system-design", Gate.DESIGN_DONE ),
      ( UI_DESIGN, "system-ui-design", Gate.UI_DESIGN_DONE ),
      ( ARCHITECTURE, "system-architecture", None ),
      ( TEST_PLAN, "system-test-plan", None ),
      ( TECH, "system-tech", Gate.TECH_DONE ),
  ]
  # The triples of `CHAIN` whose document closes a gate, in the same order.
  GATED_CHAIN = [ triple for triple in CHAIN if triple[2] is not None ]
  # The seven filenames, for deciding whether a changed file is a level document.
  BASENAMES = frozenset({ VISION, USE_CASES, DESIGN, UI_DESIGN, ARCHITECTURE, TEST_PLAN, TECH })


# ----------------------------------------------------------------------------------------
class Section:
  """
  Folder-note body section headings (H1).

  Attributes:
    SUMMARY: The `# Summary` heading carrying the plugin-owned précis/stats.
    GATES: The `# Gates` heading carrying gate callouts.
    ATTACHMENTS: The `# Attachments` heading carrying the coordinator's registry of
      non-markdown attachment files and the document each one belongs to.
    STATUS_BRIEF: The `# Status brief` heading carrying the coordinator's own
      rewritten-on-every-invocation prose, protected against foreign writers.
    COORD_RULES: The `# Coordinator rules` heading carrying operator-authored,
      persistent constraints the coordinator reads before every decision.
    COORD_COMMANDS: The `# Coordinator commands` heading carrying operator
      instructions the coordinator executes and clears; the coordinator
      locks progress marks into it and, once a command ends, lands one History line
      and clears the block.
    HISTORY: The `# History` heading: operator commands and answers, halts, test launches, releases.
  """

  # The `# Summary` heading carrying the plugin-owned précis/stats.
  SUMMARY = "# Summary"
  # The `# Gates` heading carrying gate callouts.
  GATES = "# Gates"
  # The `# Attachments` heading carrying the coordinator's registry of non-markdown attachment files and the document
  # each one belongs to.
  ATTACHMENTS = "# Attachments"
  # The `# Status brief` heading carrying the coordinator's own rewritten-on-every-invocation prose, protected
  # against foreign writers.
  STATUS_BRIEF = "# Status brief"
  # The `# Coordinator rules` heading carrying operator-authored, persistent constraints the coordinator reads before
  # every decision.
  COORD_RULES = "# Coordinator rules"
  # The `# Coordinator commands` heading carrying operator instructions the coordinator executes and clears; the
  # coordinator locks progress marks into it and, once the command ends, lands one History line and clears it.
  COORD_COMMANDS = "# Coordinator commands"
  # The `# History` heading: operator commands and answers, halts, test launches, releases.
  HISTORY = "# History"


# ----------------------------------------------------------------------------------------
class HistoryEvent:
  """
  Event keys of the language-resolved `# History` line templates.

  Attributes:
    SCAFFOLDED: An asset folder-note was scaffolded by `lazy-spec.create-asset`.
    HALTED: An asset was halted with a recorded reason.
    HALTED_JOB_DIED: An asset was halted because the work of one launch step broke off.
    HALTED_LANDING_REFUSED: An asset was halted because the result of one launch step could not be put in place.
    HALTED_CALLOUT: Tail of the persistent `[!failure]` Gates callout the same halt appends.
    CLOSED: A release was closed — its version frozen and the members its build carried released.
    VERSION_SET: An operator set a release's version outright.
    IMPLEMENTED: An asset was recorded as released because the code already implements it.
  """

  # An asset folder-note was scaffolded by `lazy-spec.create-asset`.
  SCAFFOLDED = "scaffolded"
  # An asset was halted with a recorded reason.
  HALTED = "halted"
  # An asset was halted because the work of one launch step broke off.
  HALTED_JOB_DIED = "halted-job-died"
  # An asset was halted because the result of one launch step could not be put in place.
  HALTED_LANDING_REFUSED = "halted-landing-refused"
  # Tail of the persistent `[!failure]` Gates callout the same halt appends.
  HALTED_CALLOUT = "halted-callout"
  # A release was closed — its version frozen and the members its build carried released.
  CLOSED = "closed"
  # An operator set a release's version outright.
  VERSION_SET = "version-set"
  # An asset was recorded as released because the code already implements it.
  IMPLEMENTED = "implemented"


# Protected-owner tags marking the coordinator's own sections (`#protected/<owner>/<region>`).
PROTECTED_STATUS_BRIEF = "#protected/spec/status-brief"
PROTECTED_COORD_RULES = "#protected/spec/coordinator-rules"
PROTECTED_COORD_COMMANDS = "#protected/spec/coordinator-commands"
PROTECTED_ATTACHMENTS = "#protected/spec/attachments"


# ----------------------------------------------------------------------------------------
class FlipResult:
  """
  Result-dict status and field tokens emitted by the flip-gate primitive.

  Attributes:
    STATUS: The status-field key.
    FLIPPED: The success status value.
    REFUSED: The refusal status value.
  """

  # The status-field key.
  STATUS = "status"
  # The success status value.
  FLIPPED = "flipped"
  # The refusal status value.
  REFUSED = "refused"


# Frontmatter boolean literals compared and written for gate values.
BOOL_TRUE = "true"
BOOL_FALSE = "false"


# ----------------------------------------------------------------------------------------
class PlanReview:
  """
  Constants of the calls the plugin makes to its neighbours' CLIs.

  Attributes:
    START_VERB: The review CLI subcommand that opts a document into review.
    START_TIMEOUT_S: Seconds the core call that retires a finished job's bundle may run.
  """

  # The review CLI subcommand that opts a document into review.
  START_VERB = "start"
  # Seconds the core call that retires a finished job's bundle may run.
  START_TIMEOUT_S = 60


# Run-logging helper constants.
LOG_NO_GIT = "no-git"
LOG_ROOT = ".logs"
LOG_CLAUDE = "claude"
FLIP_GATE_NAME = "lazy-spec.flip-gate"


# ----------------------------------------------------------------------------------------
class TickAction:
  """
  Action-token vocabulary of the tick workers: the gate tick and the coordinator dispatch.

  Attributes:
    ACTION: The action-field key in the result dict.
    DISPATCHED: A coordinator wake was queued.
    JOB_DONE: An active expert job's bundle carried a `DONE` marker; the
      `active_job` marker was cleared.
    JOB_CANCELLED: An active expert job's bundle carried a `CANCELLED` marker, or a
      `DONE` marker on a cancelled asset; the `active_job` marker was cleared.
    ASSET_HALTED: An active expert job's bundle carried a `DEAD` marker, or a
      `DONE` marker whose result landing was refused; the asset was halted.
    NOOP: Nothing to do this tick.
    DISPATCH_STALE: A dispatch returned an already-terminal job (a dedup hit on a
      finished-but-unconsumed bundle); the stale bundle was retired, no job marker was
      written, and the trigger that provoked it counts as handled and is not retried.
    COORDINATOR_JOB_CONSUMED: A `coordinator_job` bundle carried a `DONE` or
      `CANCELLED` marker; the bundle was retired and the marker was cleared.
    COORDINATOR_JOB_DEAD: A `coordinator_job` bundle carried a `DEAD` marker; the
      marker was cleared, the asset was NOT halted (the coordinator's own wake job
      is not a ladder expert job).
    TRIGGER: The result-dict key carrying the wake trigger a dispatch acted on.
    EXPERT: The result-dict key carrying the expert a dispatch went to.
    JOB_ID: The result-dict key carrying the job id a dispatch queued or retired.
    WARNINGS: The result-dict key carrying what the dispatched job was started without.
    REFUSED: The call named a wake the note cannot take (a release-start on a note that is not a release);
      nothing was dispatched or written.
    REASON: The result-dict key carrying a refusal's reason.
  """

  # The action-field key in the result dict.
  ACTION = "action"
  # The result-dict key carrying the wake trigger a dispatch acted on.
  TRIGGER = "trigger"
  # The result-dict key carrying the expert a dispatch went to.
  EXPERT = "expert"
  # The result-dict key carrying the job id a dispatch queued or retired.
  JOB_ID = "job_id"
  # The result-dict key carrying what the dispatched job was started without.
  WARNINGS = "warnings"
  # The call named a wake the note cannot take (a release-start on a note that is not a release); nothing was
  # dispatched or written.
  REFUSED = "refused"
  # The result-dict key carrying a refusal's reason.
  REASON = "reason"
  # A coordinator wake was queued.
  DISPATCHED = "dispatched"
  # An active expert job's bundle carried a `DONE` marker; the `active_job` marker was cleared.
  JOB_DONE = "job-done"
  # An active expert job's bundle carried a `CANCELLED` marker, or a `DONE` marker on a cancelled asset; the
  # `active_job` marker was cleared.
  JOB_CANCELLED = "job-cancelled"
  # An active expert job's bundle carried a `DEAD` marker, or a `DONE` marker whose result landing was refused;
  # the asset was halted.
  ASSET_HALTED = "asset-halted"
  # Nothing to do this tick.
  NOOP = "noop"
  # A dispatch returned an already-terminal job (a dedup hit on a finished-but-unconsumed bundle); the stale
  # bundle was retired, no job marker was written, and the trigger that provoked it is not retried.
  DISPATCH_STALE = "dispatch-stale"
  # A `coordinator_job` bundle carried a `DONE` or `CANCELLED` marker; the bundle was retired and the marker was
  # cleared.
  COORDINATOR_JOB_CONSUMED = "coordinator-job-consumed"
  # A `coordinator_job` bundle carried a `DEAD` marker; the marker was cleared, the asset was NOT halted (the
  # coordinator's own wake job is not a ladder expert job).
  COORDINATOR_JOB_DEAD = "coordinator-job-dead"


# ----------------------------------------------------------------------------------------
class GateCheckbox:
  """
  Launch-row labels, label prefix and verbs written to the folder-note's `# Gates` section.

  Attributes:
    WRITE_CODE_PLAN: Label for the code-plan-readiness checkbox.
    WRITE_TEST_PLAN: Label for the test-plan-readiness checkbox.
    WRITE_ARCHITECTURE: Label for the product note's checkbox that writes the product's
      `architecture.md`.
    REVISE_ARCHITECTURE: Label for the product note's checkbox that brings the product's `architecture.md` up
      to date with the approved designs.
    BUILD: Label for the release note's checkbox that starts the release's first build.
    START_RESEARCH: Label for the research asset's launch checkbox.
    START_RELEASE: Label for the product note's checkbox that creates a release from the current delta.
    REBUILD: Label for the release note's checkbox that pulls new approvals in and builds again.
    TEST: Label for the release note's checkbox that starts the tester job of the current build.
    CLOSE_RELEASE: Label for the close checkbox the coordinator hangs on a release note once its `spec_built`
      closes. Its tick never dispatches an expert job (it runs `release-close` directly) and so never
      carries an `active_job` entry of its own.
    REVIEW_PREFIX: Prefix of the parameterised review-launch label — the full label is this
      prefix followed by the reviewable markdown file's basename. Its tick opens a
      review rather than dispatching an expert job, so it never carries an `active_job` entry.
    WRITE_VERB: The verb, the first word of a label, shared by every `Write <doc>` row.
    REVIEW_VERB: The verb, the first word of a label, shared by every `Review <doc>` row.
    REVISE_VERB: The verb, the first word of a label, shared by every `Revise <doc>` row.
    BUILD_VERB: The verb, the first word of a label, of the release note's first-build row.
    START_VERB: The verb, the first word of a label, shared by the `Start release` and `Start research` rows.
    REBUILD_VERB: The verb, the first word of a label, of the release note's rebuild row.
    TEST_VERB: The verb, the first word of a label, of the release note's test row.
    CLOSE_VERB: The verb, the first word of a label, of the release note's close row.
    GATE_CALLOUT_MARK: Markdown callout prefix marking a gate-readiness block.
  """

  # Label for the code-plan-readiness checkbox.
  WRITE_CODE_PLAN = "Write code-plan"
  # Label for the test-plan-readiness checkbox.
  WRITE_TEST_PLAN = "Write test-plan"
  # Label for the product note's checkbox that writes the product's `architecture.md`.
  WRITE_ARCHITECTURE = "Write architecture"
  # Label for the product note's checkbox that brings the product's `architecture.md` up to date with the approved
  # designs.
  REVISE_ARCHITECTURE = "Revise architecture"
  # Label for the release note's checkbox that starts the release's first build.
  BUILD = "Build"
  # Launch label of the research asset, declared by its playbook and never parameterised.
  START_RESEARCH = "Start research"
  # Label for the product note's checkbox that creates a release from the current delta.
  START_RELEASE = "Start release"
  # Label for the release note's checkbox that pulls new approvals in and builds again.
  REBUILD = "Rebuild"
  # Label for the release note's checkbox that starts the tester job of the current build — the operator's tick is
  # the only way the test run of a build starts.
  TEST = "Test"
  # Label for the close checkbox the release coordinator hangs on a release note once its `spec_built` closes. Its
  # tick runs `release-close`, which freezes the version and releases the built members in one commit; it never
  # dispatches an expert job, so it never carries an `active_job` entry of its own.
  CLOSE_RELEASE = "Close release"
  # Prefix of the parameterised review-launch label — the full label is this prefix followed by the reviewable
  # markdown file's basename. Its tick opens a review rather than dispatching an expert job, so it never carries an
  # `active_job` entry.
  REVIEW_PREFIX = "Review "
  # The verb every `Write <doc>` row's label opens with; the rows of one verb share one gate callout.
  WRITE_VERB = "Write"
  # The verb every `Review <doc>` row's label opens with.
  REVIEW_VERB = "Review"
  # The verb every `Revise <doc>` row's label opens with.
  REVISE_VERB = "Revise"
  # The verb of the release note's first-build row.
  BUILD_VERB = "Build"
  # The verb the `Start release` and `Start research` rows' labels open with.
  START_VERB = "Start"
  # The verb of the release note's rebuild row.
  REBUILD_VERB = "Rebuild"
  # The verb of the release note's test row.
  TEST_VERB = "Test"
  # The verb of the release note's close row.
  CLOSE_VERB = "Close"
  # Markdown callout prefix marking a gate-readiness block.
  GATE_CALLOUT_MARK = "[!gate]"


# ----------------------------------------------------------------------------------------
class GateRowGroup:
  """
  The groups the `review-rows` verb lays a `# Gates` section out into.

  Attributes:
    NEXT: Rows that move the asset forward — every row but a `Review` row of a document already approved.
    REREVIEW: `Review` rows of documents already approved, where a tick re-opens a settled review.
    CONFLICTS: The coherence check's conflict callouts, laid out last.
  """

  # Rows that move the asset forward.
  NEXT = "next"
  # `Review` rows of already approved documents.
  REREVIEW = "re-review"
  # The coherence check's conflict callouts, laid out after both row groups.
  CONFLICTS = "conflicts"


# ----------------------------------------------------------------------------------------
class ConflictKey:
  """
  Frontmatter keys the coherence verbs keep on a folder-note, and the fields of one dismissal entry.

  Attributes:
    CONFLICTED: The `spec_conflicted` flag, true while the note holds at least one conflict callout.
    DISMISSED: The `spec_conflict_dismissed` list of pairs the operator marked as no conflict, kept as one-line JSON.
    INNER: The dismissal entry field naming the document on this note's side of the pair.
    WITH: The dismissal entry field naming the document on the other side of the pair.
    INNER_APPROVED_AT: The dismissal entry field holding the inner document's `spec_approved_at` at dismissal.
    WITH_APPROVED_AT: The dismissal entry field holding the other document's `spec_approved_at` at dismissal.
  """

  # The `spec_conflicted` flag, true while the note holds at least one conflict callout.
  CONFLICTED = "spec_conflicted"
  # The `spec_conflict_dismissed` list of pairs the operator marked as no conflict, kept as one-line JSON.
  DISMISSED = "spec_conflict_dismissed"
  # The dismissal entry field naming the document on this note's side of the pair.
  INNER = "inner"
  # The dismissal entry field naming the document on the other side of the pair.
  WITH = "with"
  # The dismissal entry field holding the inner document's `spec_approved_at` at dismissal.
  INNER_APPROVED_AT = "inner_approved_at"
  # The dismissal entry field holding the other document's `spec_approved_at` at dismissal.
  WITH_APPROVED_AT = "with_approved_at"


# ----------------------------------------------------------------------------------------
class ConflictCallout:
  """
  The fixed English pieces of a conflict callout in the `# Gates` section of a folder-note.

  Attributes:
    MARK: The callout type a conflict callout opens with.
    TITLE_PREFIX: The title text before the links to the conflicting documents.
    RESOLVE: The label of the box that sends the inner document back to its writer.
    DISMISS: The label of the box that records the pair as no conflict.
    MARKER_PREFIX: The text opening the trailing comment that names the callout's inner document.
  """

  # The callout type a conflict callout opens with.
  MARK = "[!warning]"
  # The title text before the links to the conflicting documents.
  TITLE_PREFIX = "Conflict with "
  # The label of the box that sends the inner document back to its writer.
  RESOLVE = "Resolve here"
  # The label of the box that records the pair as no conflict.
  DISMISS = "Not a conflict"
  # The text opening the trailing comment that names the callout's inner document.
  MARKER_PREFIX = "coherence: inner="


# ----------------------------------------------------------------------------------------
class CoherenceJob:
  """
  The fixed pieces of the coherence check's expert job.

  Attributes:
    EXPERT: The expert the check is dispatched to.
    KIND: The request kind the check's payload carries.
    PROTOCOL: The protocol reference the check's expert reads.
    SIGNALS_PROTOCOL: The expert-signals protocol reference the check's expert reads for its `Language` section.
    DEDUP_SUFFIX: The suffix the job's dedup key puts after the checked document's path.
    RESULT: The result file the expert writes into its job's `result/`.
    NEIGHBOUR_BUDGET: The most neighbour text one check names, in bytes on disk (150 KB).
  """

  # The expert the check is dispatched to.
  EXPERT = "spec.coherence-checker"
  # The request kind the check's payload carries.
  KIND = "check"
  # The protocol reference the check's expert reads.
  PROTOCOL = "lazycortex-specs:lazy-spec.coherence-protocol"
  # The expert-signals protocol reference the check's expert reads for its `Language` section.
  SIGNALS_PROTOCOL = "lazycortex-specs:lazy-spec.expert-signals-protocol"
  # The suffix the job's dedup key puts after the checked document's path.
  DEDUP_SUFFIX = ":coherence"
  # The result file the expert writes into its job's `result/`.
  RESULT = "conflicts.json"
  # The most neighbour text one check names, in bytes on disk (150 KB).
  NEIGHBOUR_BUDGET = 153600


class SplitJob:
  """
  The fixed pieces of the job that chooses the parts of a document over its limit.

  Attributes:
    KIND: The request kind the job's payload carries.
    PROTOCOL: The protocol reference the job's expert reads.
    SIGNALS_PROTOCOL: The expert-signals protocol reference the job's expert reads for its `Language` section.
    DEDUP_SUFFIX: The suffix the job's dedup key puts after the document's path.
    RESULT: The result file the expert writes into its job's `result/`.
  """

  # The request kind the job's payload carries.
  KIND = "split"
  # The protocol reference the job's expert reads.
  PROTOCOL = "lazycortex-specs:lazy-spec.split-job"
  # The expert-signals protocol reference the job's expert reads for its `Language` section.
  SIGNALS_PROTOCOL = "lazycortex-specs:lazy-spec.expert-signals-protocol"
  # The suffix the job's dedup key puts after the document's path.
  DEDUP_SUFFIX = ":split"
  # The result file the expert writes into its job's `result/`.
  RESULT = "split-plan.json"


# The ladder order the `review-rows` verb sorts gate rows by inside a group: the reading chain of documents first,
# then the launches, then closing. A row whose document or label is not listed keeps its place after the
# listed ones.
GATE_ROW_ORDER = [
    LevelDoc.VISION,
    LevelDoc.USE_CASES,
    SiblingDoc.DESIGN,
    LevelDoc.UI_DESIGN,
    LevelDoc.ARCHITECTURE,
    SiblingDoc.TEST_PLAN,
    SiblingDoc.TECH,
    SiblingDoc.CODE_PLAN,
    GateCheckbox.START_RESEARCH,
    GateCheckbox.START_RELEASE,
    GateCheckbox.BUILD,
    GateCheckbox.REBUILD,
    GateCheckbox.TEST,
    GateCheckbox.CLOSE_RELEASE,
]


# ----------------------------------------------------------------------------------------
class SpecHaltKey:
  """
  Halt-state frontmatter key for assets awaiting resolution.

  Attributes:
    HALTED: The `spec_halted` frontmatter key marking a halted asset.
  """

  # The `spec_halted` frontmatter key marking a halted asset.
  HALTED = "spec_halted"


# ----------------------------------------------------------------------------------------
class SpecMomentKey:
  """
  Frontmatter keys recording WHEN a state was reached, read by the coordinator.

  A moment is an ISO 8601 UTC datetime (`2026-09-19T08:11:19Z`). These keys replace the dates
  the coordinator used to read out of `# History` lines: the journal is for the operator, the
  moments are for the code.

  Attributes:
    APPROVED_AT: The `spec_approved_at` key on a stage-bearing document — the moment it last entered
      `approved`, present only while the document is `approved`; `lazy-spec.set-stage` writes it on entry
      and removes it on every move out of `approved`.
    AT_SUFFIX: The suffix that turns a gate key into its moment key (`spec_design_done_at`),
      written by `flip-gate` when the gate turns true and dropped when it turns false.
  """

  # The `spec_approved_at` key on a stage-bearing document — the moment it last entered `approved`, present only
  # while the document is `approved`; `lazy-spec.set-stage` writes it on entry and removes it on every move out.
  APPROVED_AT = "spec_approved_at"
  # The suffix that turns a gate key into its moment key (`spec_design_done_at`), written by `flip-gate` when the
  # gate turns true and dropped when it turns false.
  AT_SUFFIX = "_at"


# ----------------------------------------------------------------------------------------
class SpecStateKey:
  """
  Derived-state frontmatter key on an asset's status folder-note.

  Attributes:
    STATE: The `spec_state` key naming the asset's current state, one of `ASSET_STATES`.
  """

  # The `spec_state` key naming the asset's current state, one of `ASSET_STATES`.
  STATE = "spec_state"


# ----------------------------------------------------------------------------------------
class ContainerSignal:
  """
  Signal frontmatter key on a collection's group note or a product's level note, and its closed set of values.

  The icon registry paints the folder from the value. A product's level note carries `WAITS_OPERATOR` or no key.

  Attributes:
    KEY: The `spec_signal` key; absent when nothing under the note signals.
    STOPPED: An asset or release in the collection is halted.
    WAITS_OPERATOR: An asset or release in the collection waits on the operator.
    IN_PROGRESS: An asset or release in the collection is under way.
    READY: Every asset and release the collection counts is ready or released.
  """

  # The `spec_signal` key; absent when nothing under the note signals.
  KEY = "spec_signal"
  # An asset or release in the collection is halted.
  STOPPED = "stopped"
  # An asset or release in the collection waits on the operator.
  WAITS_OPERATOR = "waits-operator"
  # An asset or release in the collection is under way.
  IN_PROGRESS = "in-progress"
  # Every asset and release the collection counts is ready or released.
  READY = "ready"


# ----------------------------------------------------------------------------------------
class AttachmentKey:
  """
  Ownership frontmatter key carried by a markdown attachment.

  Attributes:
    OWNER_DOC: The `spec_owner_doc` key naming the sibling document an attachment belongs
      to, written by the expert that creates the file.
  """

  # The `spec_owner_doc` key naming the sibling document an attachment belongs to, written by the expert that creates
  # the file.
  OWNER_DOC = "spec_owner_doc"


# ----------------------------------------------------------------------------------------
class JobMarker:
  """
  Field names of the per-note job markers in the runtime sidecar.

  The names cover each marker's sub-fields and the wake token one carries. They name fields of
  `.runtime/lazy-specs.jobs.json`, not frontmatter: the markers are runtime state the spec system owns,
  invisible in the folder-note and unreachable by a hand-edit (`spec_job_markers.py`). The coordinator and
  launch-checkbox job fields each carry a dict — `{trigger, expert, job_id}` for the coordinator's own
  one-job-per-asset slot, `{checkbox, expert, job_id}` for the asset's launch-checkbox job slot — kept in separate
  fields so a coordinator job never collides with a ladder job.

  Attributes:
    COORDINATOR_JOB: The coordinator job currently in flight on the asset.
    ACTIVE_JOB: The launch-checkbox expert job currently in flight on the asset.
    PENDING_WAKE: The wake raised on the note that `coordinator_dispatch` has yet to consume.
    JOB_DONE: The `PENDING_WAKE` value a cleared `ACTIVE_JOB` raises.
    DECLINED: A wake the note still owes: one the busy-guard declined while a coordinator job was running, or one
      a document whose stage lags its accepted verdict raised; redeemed by re-resolving triggers against the
      asset's current state once no job holds it.
    TICK_PENDING: The `PENDING_WAKE` value a retired coordinator job raises when the note it leaves still holds a
      ticked launch row; redeemed by re-resolving triggers against the asset's current state, falling back to the
      `tick-pending` trigger when nothing more specific resolves. The postman sweep delivers it like `JOB_DONE`,
      and any dispatch of the asset consumes it, like `DECLINED`.
    EDIT_MOVED: The `PENDING_WAKE` value raised on an asset that changed its folder while an operator's commit on it
      still waited for its dispatch; redeemed like `DECLINED`, falling back to the `operator-edit` trigger. The
      postman sweep delivers it like `JOB_DONE`, and any dispatch of the asset consumes it.
    CHECKBOX: The checkbox-label field in the active-job dict.
    TRIGGER: The wake-trigger-token field in the coordinator-job dict — the `CHECKBOX` analogue,
      naming what woke the coordinator (operator edit, command, question answer, routing)
      instead of which checkbox was ticked.
    EXPERT: The expert-name field in the job dicts.
    JOB_ID: The job-id field in the job dicts.
    KIND_COORDINATOR: The `mark-job` CLI token selecting `COORDINATOR_JOB`.
    KIND_ACTIVE: The `mark-job` CLI token selecting `ACTIVE_JOB`.
    KIND_WAKE: The `mark-job` CLI token selecting `PENDING_WAKE`.
    COHERENCE_JOBS: The coherence checks tracked for the note's documents, at most one per document.
    REQUIRES_JOB: The search for the assets of other products a feature needs, `{doc, expert, job_id}`, in flight on
      the feature.
    SPLIT_JOBS: The jobs choosing the parts of the note's documents that are over their limit, at most one per
      document.
    DOC: The document field of one coherence-job or split-job member.
    THEN: The review verb that opens the edit a split job holds back, on a member whose job was queued for another.
    WRITER: The main-writer override of that edit, when it names one.
    DROPPED: A field a coherence-job member written by an earlier version may carry; nothing reads it.
    HISTORY: A field a coherence-job member written by an earlier version may carry; the check it stands on has
      landed.
    DEAD_JOBS: The launch-checkbox jobs that died on the note and whose bundles nobody retired yet.
    LAST_JOB: The launch-checkbox job last let go on the note, by the poller or by a cancel, kept so the
      coordinator can find the finished job's response.
    OUTCOME: The field of the `LAST_JOB` dict naming how the job ended — the outcome the job's response reports,
      or the bundle marker when it left no response.
    MARKER: The field of the `LAST_JOB` dict holding the job's terminal bundle marker, lowercased; `cancelled`
      for a job a cancel let go before it ended.
  """

  # The coordinator job currently in flight on the asset.
  COORDINATOR_JOB = "coordinator_job"
  # The launch-checkbox expert job currently in flight on the asset.
  ACTIVE_JOB = "active_job"
  # The wake raised on the note that `coordinator_dispatch` has yet to consume.
  PENDING_WAKE = "pending_wake"
  # The `PENDING_WAKE` value a cleared `ACTIVE_JOB` raises.
  JOB_DONE = "job-done"
  # A wake the note still owes: one the busy-guard declined while a coordinator job was running, or one a document
  # whose stage lags its accepted verdict raised; redeemed by re-resolving triggers against the asset's current
  # state once no job holds it.
  DECLINED = "declined"
  # The `PENDING_WAKE` value a retired coordinator job raises when the note it leaves still holds a ticked launch
  # row;
  # redeemed by re-resolving triggers against the asset's current state, falling back to the `tick-pending` trigger
  # when nothing more specific resolves. The postman sweep delivers it like `JOB_DONE`, and any dispatch of the asset
  # consumes it, like `DECLINED`.
  TICK_PENDING = "tick-pending"
  # The `PENDING_WAKE` value raised on an asset that changed its folder while an operator's commit on it still waited
  # for its dispatch; redeemed like `DECLINED`, falling back to the `operator-edit` trigger. The postman sweep
  # delivers it like `JOB_DONE`, and any dispatch of the asset consumes it.
  EDIT_MOVED = "edit-moved"
  # The checkbox-label field in the active-job dict.
  CHECKBOX = "checkbox"
  # The wake-trigger-token field in the coordinator-job dict — the `CHECKBOX` analogue, naming what woke the
  # coordinator (operator edit, command, question answer, routing) instead of which checkbox was ticked.
  TRIGGER = "trigger"
  # The expert-name field in every job dict.
  EXPERT = "expert"
  # The job-id field in every job dict.
  JOB_ID = "job_id"
  # The `mark-job` CLI token selecting `COORDINATOR_JOB`.
  KIND_COORDINATOR = "coordinator"
  # The `mark-job` CLI token selecting `ACTIVE_JOB`.
  KIND_ACTIVE = "active"
  # The `mark-job` CLI token selecting `PENDING_WAKE`.
  KIND_WAKE = "wake"
  # The coherence checks tracked for the note's documents, at most one per document.
  COHERENCE_JOBS = "coherence_jobs"
  # The jobs choosing the parts of the note's documents that are over their limit, at most one per document.
  SPLIT_JOBS = "split_jobs"
  # The search for the assets of other products a feature needs, in flight on the feature.
  REQUIRES_JOB = "requires_job"
  # The checked-document field of one coherence-job member.
  DOC = "doc"
  # The review verb of the edit a split job holds back, on a member whose job was queued for another edit.
  THEN = "then"
  # The main-writer override of that edit.
  WRITER = "writer"
  # A field a coherence-job member written by an earlier version may carry; nothing reads it.
  DROPPED = "dropped"
  # A field a coherence-job member written by an earlier version may carry; the check it stands on has landed.
  HISTORY = "history"
  # The launch-checkbox jobs that died on the note and whose bundles nobody retired yet.
  DEAD_JOBS = "dead_jobs"
  # The launch-checkbox job last let go on the note, by the poller or by a cancel, kept so the coordinator can find
  # the finished job's response.
  LAST_JOB = "last_job"
  # The field of the `LAST_JOB` dict naming how the job ended — the outcome the job's response reports, or the
  # bundle marker when it left no response.
  OUTCOME = "outcome"
  # The field of the `LAST_JOB` dict holding the job's terminal bundle marker, lowercased; `cancelled` for a job a
  # cancel let go before it ended.
  MARKER = "marker"


# ----------------------------------------------------------------------------------------
class PluginErrorCause:
  """
  Stable `--cause` tokens the specs plugin reports to the core error ledger.

  Attributes:
    RELEASE_OWNER_WAKE_FAILED: A best-effort wake of a release owner's level note raised after the change that
      triggered it had already landed.
    ICON_REPAINT_FAILED: A best-effort icon repaint of the notes a commit carries that failed; the commit went
      ahead without the repaint.
    LANDING_REFUSED: A finished job's result could not be put in the asset folder; the asset was halted.
    RELEASE_MEMBER_WAKE_FAILED: A best-effort wake of an asset a release carries raised after the release's own
      scaffold, refresh, close, cancel or un-cancel commit had already landed.
    RELEASE_START_WAKE_FAILED: A best-effort wake of an open release, or the lookup of that release, raised after
      the change of an asset that called for it had already landed.
    QUEUED_JOB_CANCEL_FAILED: A coordinator job queued by a tick whose note commit then failed could not be
      cancelled; it stays queued.
    RUNTIME_SIDECAR_CORRUPT: A runtime sidecar did not read as a JSON object store; it was moved aside and the
      store started empty.
    CASCADE_WAKE_FAILED: A best-effort wake of a change whose cascade waits for a target raised after the approval
      of the target's document had already landed.
    ASSET_MATERIALIZED_WAKE_FAILED: A best-effort wake of an asset materialized from an expert's proposal raised
      after the commit that created or attributed it had already landed.
    COHERENCE_APPLY_FAILED: A finished coherence check's result could not be applied; its conflicts were not hung
      and the asset went on.
    SPLIT_APPLY_FAILED: A document over its limit was not split, or its edit did not open after the split.
    REQUIRES_DISPATCH_FAILED: The search for the assets a feature needs could not be queued after its approval
      landed.
    REQUIRES_APPLY_FAILED: A finished search for the assets a feature needs gave no usable result; the feature's list
      was left as it was.
    UNCANCEL_STAMP_DROP_FAILED: The cancellation's stamp could not be dropped from an un-cancelled asset's last job
      after the un-cancel landed.
    UNCANCEL_WAKE_FAILED: A best-effort wake of an un-cancelled asset's own coordinator raised after the un-cancel
      had already landed.
    REVIEW_REWAKE_FAILED: A review whose job a rolled-back stop cancelled could not be woken again, so it waits
      without a job.
    CANCELLED_JOB_STATE_UNREADABLE: The state of a job whose cancel failed could not be read, so its cancel-failure
      incident was left open unchecked.
    ASSET_PLACE_FAILED: A finished or reopened asset could not be moved to its place after the change of its marks
      had already landed.
    STAGE_LAG: An approved document stayed at `draft` after the coordinator was woken over it once.
    JOB_INPUT: A job was started without all of its input, or could not be started at all.
  """

  # An approved document stayed at `draft` after the coordinator was woken over it once.
  STAGE_LAG = "stage-lag"
  # A job was started without all of its input, or could not be started at all.
  JOB_INPUT = "job-input"

  # A finished or reopened asset could not be moved to its place after the change of its marks had already landed.
  ASSET_PLACE_FAILED = "asset-place-failed"

  # A best-effort wake of a release owner's level note raised after the change that triggered it had already landed.
  RELEASE_OWNER_WAKE_FAILED = "release-owner-wake-failed"
  # A best-effort icon repaint of the notes a commit carries failed; the commit went ahead without the repaint.
  ICON_REPAINT_FAILED = "icon-repaint-failed"
  # A finished job's result could not be put in the asset folder; the asset was halted.
  LANDING_REFUSED = "landing-refused"
  # A best-effort wake of an asset a release carries raised after the release's own scaffold, refresh, close,
  # cancel or un-cancel commit had already landed.
  RELEASE_MEMBER_WAKE_FAILED = "release-member-wake-failed"
  # A best-effort wake of an open release, or the lookup of that release, raised after the change of an asset that
  # called for it had already landed.
  RELEASE_START_WAKE_FAILED = "release-start-wake-failed"
  # A coordinator job queued by a tick whose note commit then failed could not be cancelled; it stays queued.
  QUEUED_JOB_CANCEL_FAILED = "queued-job-cancel-failed"
  # A runtime sidecar did not read as a JSON object store; it was moved aside and the store started empty.
  RUNTIME_SIDECAR_CORRUPT = "runtime-sidecar-corrupt"
  # A best-effort wake of a change whose cascade waits for a target raised after the approval of the target's
  # document had already landed.
  CASCADE_WAKE_FAILED = "cascade-wake-failed"
  # A best-effort wake of an asset materialized from an expert's proposal raised after the commit that created or
  # attributed it had already landed.
  ASSET_MATERIALIZED_WAKE_FAILED = "asset-materialized-wake-failed"
  # A finished coherence check's result could not be applied; its conflicts were not hung and the asset went on.
  COHERENCE_APPLY_FAILED = "coherence-apply-failed"
  # A document over its limit was not split, or its edit did not open after the split.
  SPLIT_APPLY_FAILED = "split-apply-failed"
  # The search for the assets a feature needs could not be queued after its approval landed.
  REQUIRES_DISPATCH_FAILED = "requires-dispatch-failed"
  # A finished search for the assets a feature needs gave no usable result; the feature's list was left as it was.
  REQUIRES_APPLY_FAILED = "requires-apply-failed"
  # The cancellation's stamp could not be dropped from an un-cancelled asset's last job after the un-cancel landed.
  UNCANCEL_STAMP_DROP_FAILED = "uncancel-stamp-drop-failed"
  # A best-effort wake of an un-cancelled asset's own coordinator raised after the un-cancel had already landed.
  UNCANCEL_WAKE_FAILED = "uncancel-wake-failed"
  # A review whose job a rolled-back stop cancelled could not be woken again, so it waits without a job.
  REVIEW_REWAKE_FAILED = "review-rewake-failed"
  # The state of a job whose cancel failed could not be read, so its cancel-failure incident was left open unchecked.
  CANCELLED_JOB_STATE_UNREADABLE = "cancelled-job-state-unreadable"


# ----------------------------------------------------------------------------------------
class PluginIncident:
  """
  The families of error-ledger incidents this plugin opens, each named by the lead-in of its incident keys.

  A lead-in ending with a colon is followed by the subject the incident is about; one without a colon is the
  whole key.

  Attributes:
    WAKE: A coordinator could not be woken.
    CLOSE_OWNER_WAKE: The owner of a closed release could not be looked up.
    WAITING_OWNERS: The products waiting for an asset could not be looked up.
    CASCADE_LOOKUP: The changes waiting for a target could not be looked up.
    RELEASE_LOOKUP: The open release an asset's change belongs to could not be looked up.
    REQUIRES_DISPATCH: The search for the assets a feature needs could not be queued.
    REQUIRES_APPLY: The search for the assets a feature needs gave no usable answer.
    JOB_CANCEL: A queued coordinator job could not be cancelled.
    JOB_STATE: The state of a job that could not be cancelled could not be read.
    LANDING_REFUSED: A job's result could not be put in the asset folder.
    COHERENCE_APPLY: A coherence check's result could not be applied.
    SPLIT_APPLY: A document over its limit was not split, or its edit did not open after the split.
    UNCANCEL_STAMP: The cancellation's stamp stayed on an un-cancelled asset's last job.
    REVIEW_REWAKE: A review that lost its job could not be woken again.
    SIDECAR_CORRUPT: A runtime sidecar was no store and was moved aside.
    UPSTREAM_SYNC: An upstream unit could not be synced; an earlier version opened it, this one only closes it.
    ICON_REPAINT: The icons of a commit's notes could not be repainted.
    ASSET_PLACE: A finished or reopened asset could not be moved to its place.
    STAGE_LAG: An approved document stayed at `draft`.
    JOB_INPUT: A job lacked a part of its input, or could not be started.
  """

  # A coordinator could not be woken; followed by the note it was to be woken on.
  WAKE = "spec-wake:"

  # Decision: the value keeps `publish`, not `close` — an incident already open in a repository is remembered under
  # it, and a new text would leave that incident open for good.

  # The owner of a closed release could not be looked up; followed by the release's folder.
  CLOSE_OWNER_WAKE = "spec-publish-owner-wake:"
  # The products waiting for an asset could not be looked up; followed by the asset's status note.
  WAITING_OWNERS = "spec-waiting-owners:"
  # The changes waiting for a target could not be looked up; followed by the target's folder.
  CASCADE_LOOKUP = "spec-cascade-lookup:"
  # The open release an asset's change belongs to could not be looked up; followed by the asset's status note.
  RELEASE_LOOKUP = "spec-release-lookup:"
  # The search for the assets a feature needs could not be queued; followed by the feature's status note.
  REQUIRES_DISPATCH = "spec-requires-dispatch:"
  # The search for the assets a feature needs gave no usable answer; followed by the feature's status note.
  REQUIRES_APPLY = "spec-requires:"
  # A queued coordinator job could not be cancelled; followed by `<expert>/<job id>`.
  JOB_CANCEL = "spec-job-cancel:"
  # The state of a job that could not be cancelled could not be read; followed by `<expert>/<job id>`.
  JOB_STATE = "spec-job-state:"
  # A job's result could not be put in the asset folder; followed by `<status note>/<expert>/<job id>`.
  LANDING_REFUSED = "landing-refused:"
  # A coherence check's result could not be applied; followed by `<folder-note>/<job id>`.
  COHERENCE_APPLY = "spec-coherence-apply:"
  # A document over its limit was not split, or its edit did not open after the split.
  SPLIT_APPLY = "spec-split-apply:"
  # The cancellation's stamp stayed on an un-cancelled asset's last job; followed by the asset's status note.
  UNCANCEL_STAMP = "spec-uncancel-stamp:"
  # A review that lost its job could not be woken again; followed by the document.
  REVIEW_REWAKE = "spec-review-rewake:"
  # A runtime sidecar was no store and was moved aside; followed by the sidecar's file name.
  SIDECAR_CORRUPT = "spec-sidecar-corrupt:"
  # An upstream unit could not be synced; followed by `<source key>/<mount>/<unit>`. An earlier version opened it;
  # nothing opens it any more, and the sweep closes what is still open.
  UPSTREAM_SYNC = "upstream-sync:"
  # The icons of a commit's notes could not be repainted; the whole key.
  ICON_REPAINT = "spec-icon-repaint"
  # A finished or reopened asset could not be moved to its place; followed by the asset's status note.
  ASSET_PLACE = "spec-asset-place:"
  # An approved document stayed at `draft`; followed by `<folder-note>/<document name>`.
  STAGE_LAG = "spec-stage-lag:"
  # A job lacked a part of its input, or could not be started; followed by `<folder-note>/<step>`.
  JOB_INPUT = "spec-job-input:"


# ----------------------------------------------------------------------------------------
class CoordinatorTrigger:
  """
  Wake-trigger tokens a dispatched coordinator job carries in `payload.trigger`.

  Attributes:
    OPERATOR_EDIT: A non-`@bot.`-authored commit that changed the asset note, or — on a grouped tick — a sibling
      doc not carrying `review_active: true`, whose edits are the review loop's business until `DOC_TRANSITION`
      covers its review ending (operator decision 2026-08-15); reported by the
      `lazy-spec.asset-coordinator-watch` git-watch routine. Commits that changed only the text of the asset's
      documents, its code and test reports aside, wake nobody. Also the token of a `spec_cancelled` change
      nothing else woke on, whoever committed it, and of a redeemed wake that resolves nothing more specific.
    COMMAND: A non-empty `# Coordinator commands` section.
    ANSWER: A ticked option under one of the coordinator's own `[!question]` callouts.
    JOB_DONE: The sidecar's `active_job` marker was cleared and a `JobMarker.PENDING_WAKE` of
      `job-done` raised in its place — a launch-checkbox job's terminal marker was just applied
      (`gate_tick.apply_job_marker`). Wakes the coordinator regardless of who authored the
      commit this tick carries: the bot-suppression rule exists to ignore the coordinator's own
      idle re-triggers, not to hide a real state transition the playbook's acceptance cycle
      (Chapter 8) needs to react to — the exemption is per-transition, not per-author, and
      the raised flag rather than any commit's identity is what makes the wake visible.
    DOC_TRANSITION: A sibling doc's `review_result` appeared, changed or was cleared against the value previously
      recorded on the asset's status note (`SpecCoordinatorDocStateKey.STATE`), or stands unchanged while the
      doc's stage lags the accepted verdict and that lag has woken nobody yet. Wakes the coordinator whoever
      authored the sibling doc's commit: like `JOB_DONE`, it is judged by the state found and not by the author,
      so a commit that leaves both the verdict and the stage in step never fires it.
    ASSET_APPROVED: An asset's approval or cancellation changed, or the search for the assets it needs landed;
      dispatched one hop upward onto the level note of the product that owns releases, so it can rehang
      `Start release` and rewrite its brief. Carries `payload["asset"]` naming the asset's token relative to the
      root of the product that owns releases, not to the asset's own product. Synthetic, never derived from
      `item`; it creates and launches nothing.
    RELEASE_START: A release's own coordinator is woken one hop downward after `Start release`, and again
      whenever a later change bears on what the open release builds: a document of a member or the product's
      `architecture.md` approved, a member cancelled or un-cancelled, an asset moved into or out of the delta.
      Synthetic, never derived from `item`.
    RELEASE_CLOSED: A release was closed, or an asset a feature needs was released or cancelled; raised on the
      level note of the release owner concerned. Synthetic, never derived from `item`.
    DOC_LANDED: A level document entered review while the level note still hangs its `Write` row, regardless of
      the commit's author.
    RELEASE_MEMBER: A release painted the asset `in-release`, `awaiting-release` or done; raised on the asset's
      status note after the release's own commit landed. Synthetic, never derived from `item`.
    TICK_PENDING: A retired coordinator job left a ticked launch row standing on the note and a
      `JobMarker.PENDING_WAKE` of `tick-pending` was raised; the fallback trigger when redeeming that flag resolves
      nothing more specific. A job carrying it never raises the flag again on its own retirement.
    STATE_RECHECK: A request to judge the asset's `spec_state` and `# Status brief` afresh, raised on an asset's
      status note by the spec doctor for an asset whose state the audit found wrong, or by hand through the
      `recheck-state` verb. Synthetic, never derived from `item`; it creates and launches nothing.
    CASCADE_TARGET_APPROVED: A document of a target a change's cascade waits for was approved; raised on the
      change's status note after the target's own wake landed, so the change carries its cascade on. Carries
      `payload["target"]`, the `spec_targets` token naming that target. Synthetic, never derived from `item`.
    ASSET_MATERIALIZED: An asset was materialized from an expert's proposal, or a materialized asset got the link to
      the document its proposal stood in; raised on the asset's status note after that commit landed, so the asset
      hangs its first rows and gets its first brief. Synthetic, never derived from `item`; it launches nothing.
  """

  # A non-`@bot.`-authored commit that changed the asset note, or — on a grouped tick — a sibling doc not carrying
  # `review_active: true`, whose edits are the review loop's business until `DOC_TRANSITION` covers its review
  # ending (operator decision 2026-08-15); reported by the `lazy-spec.asset-coordinator-watch` git-watch routine.
  # Commits that changed only the text of the asset's documents, its code and test reports aside, wake nobody. Also
  # the token of a `spec_cancelled` change nothing else woke on, whoever committed it, and of a redeemed wake that
  # resolves nothing more specific.
  OPERATOR_EDIT = "operator-edit"
  # A non-empty `# Coordinator commands` section.
  COMMAND = "command"
  # A ticked option under one of the coordinator's own `[!question]` callouts.
  ANSWER = "answer"
  # The sidecar's `active_job` marker was cleared and a `JobMarker.PENDING_WAKE` of `job-done` raised in its place —
  # a launch-checkbox job's terminal marker was just applied (`gate_tick.apply_job_marker`). Wakes the coordinator
  # regardless of who authored the commit this tick carries: the bot-suppression rule exists to ignore the
  # coordinator's own idle re-triggers, not to hide a real state transition the playbook's acceptance cycle (Chapter
  # 8) needs to react to — the exemption is per-transition, not per-author, and the raised flag rather than any
  # commit's identity is what makes the wake visible.
  JOB_DONE = "job-done"
  # A sibling doc's `review_result` appeared, changed or was cleared against the value previously recorded on the
  # asset's status note (`SpecCoordinatorDocStateKey.STATE`), or stands unchanged while the doc's stage lags the
  # accepted verdict and that lag has woken nobody yet. Wakes the coordinator whoever authored the sibling doc's
  # commit: like `JOB_DONE`, it is judged by the state found and not by the author, so a commit that leaves both
  # the verdict and the stage in step never fires it.
  DOC_TRANSITION = "doc-transition"
  # An asset's approval or cancellation changed, or the search for the assets it needs landed; dispatched one hop
  # upward onto the level note of the product that owns releases, so it can rehang `Start release` and rewrite its
  # brief. Carries `payload["asset"]` naming the asset's token relative to the root of the product that owns
  # releases, not to the asset's own product. Synthetic, never derived from `item`; it creates and launches
  # nothing.
  ASSET_APPROVED = "asset-approved"
  # A release's own coordinator is woken one hop downward after `Start release`, and again whenever a later change
  # bears on what the open release builds: a document of a member or the product's `architecture.md` approved, a
  # member cancelled or un-cancelled, an asset moved into or out of the delta. Synthetic, never derived from
  # `item`.
  RELEASE_START = "release-start"
  # A release of the product that owns releases was closed, dispatched one hop upward onto that product's level
  # note after the closing commit, so it can recompute the delta, hang or take down `Start release` and rewrite its
  # brief. Also raised on the level note of another product once an asset its features need was released or
  # cancelled. Synthetic, never derived from `item`; it creates and launches nothing.
  RELEASE_CLOSED = "release-closed"
  # A level document entered review while the level note still hangs its `Write` row — a document put into review
  # from outside the level's own ladder. Wakes the level note whoever authored the commit; the coordinator takes
  # the row down and creates nothing.
  DOC_LANDED = "doc-landed"
  # A release painted the asset `in-release`, `awaiting-release` or done, dispatched onto the asset's status note
  # after the release's own scaffold, refresh or closing commit landed, so the asset brings its own summary up to
  # date. Synthetic, never derived from `item`; it creates and launches nothing.
  RELEASE_MEMBER = "release-member"
  # A retired coordinator job left a ticked launch row standing on the note and a `JobMarker.PENDING_WAKE` of
  # `tick-pending` was raised; the fallback trigger when redeeming that flag resolves nothing more specific. A job
  # carrying it never raises the flag again on its own retirement.
  TICK_PENDING = "tick-pending"
  # A request to judge the asset's `spec_state` and `# Status brief` afresh, raised on an asset's status note by the
  # spec doctor for an asset whose state the audit found wrong, or by hand through the `recheck-state` verb.
  # Synthetic, never derived from `item`; it creates and launches nothing.
  STATE_RECHECK = "state-recheck"
  # A document of a target a change's cascade waits for was approved, dispatched onto the change's status note after
  # the target's own wake landed, so the change carries its cascade on. Carries `payload["target"]`, the
  # `spec_targets` token naming that target. Synthetic, never derived from `item`.
  CASCADE_TARGET_APPROVED = "cascade-target-approved"
  # An asset was materialized from an expert's proposal, or a materialized asset got the link to the document its
  # proposal stood in, dispatched onto the asset's status note after that commit landed, so the asset hangs its first
  # rows and gets its first brief. Synthetic, never derived from `item`; it launches nothing.
  ASSET_MATERIALIZED = "asset-materialized"



# The answer key of a gate or key write that did not commit, naming every file it rewrote for the caller's commit.
TOUCHED_PATHS = "touched_paths"

# ----------------------------------------------------------------------------------------
class CoordinatorPlaybook:
  """
  Playbook references a dispatched coordinator job carries.

  Attributes:
    COORDINATION_PLAYBOOK: The coordinators' common playbook, carried by every coordinator job.
    GATE_RULES: The one source of the gate rules, carried by every coordinator job beside the common playbook.
    RELEASE_GATE_RULES: The gate rules only a release note reads, carried by a job woken on a release note.
    LEVEL_GATE_RULES: The level gate rules, carried by a job woken on a level note.
    JOB_RESULT_PLAYBOOK: The playbook slice for a `job-done` wake, carried beside the common playbook.
    COHERENCE_PLAYBOOK: The playbook slice for a `doc-transition` wake, carried beside the common playbook.
    DISPATCHER_CALLOUTS: The core markdown part of the operator <-> dispatcher channel, carried by every coordinator
      job.
  """

  # The coordinators' common playbook, carried by every coordinator job.
  COORDINATION_PLAYBOOK = "lazycortex-specs:lazy-spec.coordination-playbook"
  # The one source of the gate rules, carried by every coordinator job beside the common playbook.
  GATE_RULES = "lazycortex-specs:lazy-spec.gate-rules"
  # The gate rules only a release note reads, carried beside the gate rules by a job woken on a release note.
  RELEASE_GATE_RULES = "lazycortex-specs:lazy-spec.release-gate-rules"
  # The level gate rules, carried beside the gate rules by a job woken on a level note.
  LEVEL_GATE_RULES = "lazycortex-specs:lazy-spec.level-gate-rules"
  # The playbook slice for a `job-done` wake, carried beside the common playbook.
  JOB_RESULT_PLAYBOOK = "lazycortex-specs:lazy-spec.job-result-playbook"
  # The playbook slice for a `doc-transition` wake, carried beside the common playbook.
  COHERENCE_PLAYBOOK = "lazycortex-specs:lazy-spec.coherence-playbook"
  # The core markdown part of the operator <-> dispatcher channel, carried by every coordinator job.
  DISPATCHER_CALLOUTS = "lazycortex-core:lazy-core.markdown-dispatcher-callouts"


# ----------------------------------------------------------------------------------------
class AnsweredQuestionKey:
  """
  Frontmatter key recording the content fingerprint of the last `[!question]` answer the
  `lazy-spec.asset-coordinator-watch` worker has already dispatched on.

  Worker-internal bookkeeping, not part of the coordinator persona's own writable schema — only the
  plugin's own code ever sets it, so the persona can't clear or game it through `note-set-key`. A
  content hash rather than a commit sha (a sha-valued marker can name a commit the daemon later
  rewrites or destroys on push conflict) — the fingerprint survives a destroyed removal commit
  resurrecting the identical ticked block.

  Attributes:
    FINGERPRINT: The `spec_coordinator_answered` frontmatter key.
  """

  # The `spec_coordinator_answered` frontmatter key.
  FINGERPRINT = "spec_coordinator_answered"


# ----------------------------------------------------------------------------------------
class SpecCoordinatorDocStateKey:
  """
  Frontmatter key recording the last `review_result` value this worker has already dispatched
  `CoordinatorTrigger.DOC_TRANSITION` on, per sibling-doc basename.

  Worker-internal bookkeeping, same convention as `AnsweredQuestionKey` — only the plugin's own
  code ever sets it, so the persona can't clear or game it through `note-set-key`. Content-shaped
  rather than sha-keyed: the value is the sibling's own `review_result` string, not a commit
  reference, so it keeps meaning across a rewritten or destroyed commit exactly like
  `AnsweredQuestionKey`'s fingerprint.

  Attributes:
    STATE: The `spec_coordinator_doc_state` frontmatter key. Its value is a JSON object mapping
      a sibling-doc basename (`design.md`, `code-plan.md`, ...) to the `review_result` value last
      seen on that doc when this worker dispatched `DOC_TRANSITION` for it.
    REVIEW_REOPENED: The doc-state marker value recorded when a sibling's `review_result` is cleared (review
      reopened), or when its stage lags an accepted verdict, so that the standing verdict fires again.
  """

  # The `spec_coordinator_doc_state` frontmatter key. Its value is a JSON object mapping a sibling-doc basename
  # (`design.md`, `code-plan.md`, ...) to the `review_result` value last seen on that doc when this worker dispatched
  # `DOC_TRANSITION` for it.
  STATE = "spec_coordinator_doc_state"
  # The doc-state marker value recorded when a sibling's `review_result` is cleared (review reopened), or when its
  # stage lags an accepted verdict, so that the standing verdict fires again.
  REVIEW_REOPENED = ""


# ----------------------------------------------------------------------------------------
class SpecCoordinatorReadyStateKey:
  """
  Frontmatter key recording this asset's own approval-gate values, and a change's cascade flag, as last observed
  by this worker, so a later wake can tell whether `spec_design_done` / `spec_cancelled` / `spec_cascade_done`
  actually changed value rather than fired for an unrelated reason.

  Worker-internal bookkeeping, same convention as `SpecCoordinatorDocStateKey` — only
  `coordinator_dispatch.py`'s own direct write path ever sets it. Content-shaped rather than
  sha-keyed: the value is the gates' own booleans, not a commit
  reference, so it keeps meaning across a rewritten or destroyed commit.

  Attributes:
    STATE: The `spec_coordinator_ready_state` frontmatter key. Its value is a JSON object
      `{Gate.DESIGN_DONE: bool, Gate.SPEC_CANCELLED: bool}` snapshotting the gates this worker watches for a
      crossing, for the upward wake of the release owner's level note; a change's object also carries
      `SpecCascadeKey.DONE`, whose crossing wakes the open release. Only these keys are tracked; a release's
      closing wakes the owner through its own path, not through this marker.
  """

  # The `spec_coordinator_ready_state` frontmatter key. Its value is a JSON object `{Gate.DESIGN_DONE: bool,
  # Gate.SPEC_CANCELLED: bool}` snapshotting the gates this worker watches for a crossing, for the upward wake of the
  # release owner's level note; a change's object also carries `SpecCascadeKey.DONE`, whose crossing wakes the open
  # release. Only these keys are tracked; a release's closing wakes the owner through its own path, not through
  # this marker.
  STATE = "spec_coordinator_ready_state"


# ----------------------------------------------------------------------------------------
class SpecTargetsKey:
  """
  Frontmatter key for a change asset's list of design-cascade target features.

  Attributes:
    TARGETS: The `spec_targets` frontmatter key naming the feature assets a
      change's design cascades into.
  """

  # The `spec_targets` frontmatter key naming the feature assets a change's design cascades into.
  TARGETS = "spec_targets"


# ----------------------------------------------------------------------------------------
class CascadeLabel:
  """
  Virtual dispatch-label constants for the change-cascade jobs.

  Unlike a `GateCheckbox` label, none of these ever appears as a ticked `[!gate]` block in
  `# Gates` — the cascade dispatches automatically once a change's design is approved, with no
  operator tick. They share `gate_dispatch`'s wire-bundle shape and the `active_job` marker /
  dedup-key machinery with the launch ladder's checkboxes, so the resulting History lines and
  dedup keys read consistently with the ladder's own.

  Attributes:
    DESIGN: The designer half of the pair — folds the change's Target State into the target
      feature's own `design.md`.
    CHECK: The counter-check — the change's own writer checks the change's `design.md` against
      the target's approved `design.md`.
    TEST_PLAN: The tester half of the pair — folds the same delta into the target's own `test-plan.md`,
      dispatched once the design fold of every declared target has converged.
  """

  # Domain(spec.lifecycle):
  # # A change's design cascades into its targets automatically
  # Once a change's own design is accepted, its approved delta is folded into every feature it
  # targets without an operator ticking anything — first into the target's own design, then,
  # once that step finishes, into the target's own test plan. The two steps always run in that
  # order because the second step folds a delta whose shape the first step just settled; folding
  # the test-plan half first would have nothing accepted yet to fold against.

  # The designer half of the pair — folds the change's Target State into the target feature's own `design.md`.
  DESIGN = "Cascade design"
  # The counter-check — the change's own writer checks the change's `design.md` against the target's approved one.
  CHECK = "Cascade check"
  # The tester half of the pair — folds the same delta into the target's own `test-plan.md`, dispatched once the
  # design fold of every declared target has converged.
  TEST_PLAN = "Cascade test-plan"


# ----------------------------------------------------------------------------------------
class SpecCascadeKey:
  """
  Frontmatter keys tracking a change asset's progress cascading into its `spec_targets`.

  Attributes:
    DONE: The `spec_cascade_done` flag set once every declared target is accounted for in
      `TARGETS_DONE` — either folded by a completed designer/tester pair, or skipped because
      the token never resolved to an existing asset.
    TARGETS_DONE: The `spec_cascade_targets_done` list of product-relative target path tokens no
      longer pending dispatch: each either completed its designer/tester pair or never resolved to
      an existing asset, so it does not block every later target forever.
    DESIGN_DIGEST: The `spec_cascade_design_digest` digest of the change's `design.md` content the current cascade
      round carries into the targets.
    ROUND_AT: The `spec_cascade_round_at` moment the change's `design.md` was approved with that content; a target
      counts as folded only once its own `design.md` is approved after it.
  """

  # The `spec_cascade_done` flag set once every declared target is accounted for in `TARGETS_DONE` — either folded by
  # a completed designer/tester pair, or skipped because the token never resolved to an existing asset.
  DONE = "spec_cascade_done"
  # The `spec_cascade_targets_done` list of product-relative target path tokens no longer pending dispatch: each
  # either completed its designer/tester pair or never resolved to an existing asset, so it does not block every
  # later target forever.
  TARGETS_DONE = "spec_cascade_targets_done"
  # The `spec_cascade_design_digest` digest of the change's `design.md` content the current cascade round carries
  # into the targets.
  DESIGN_DIGEST = "spec_cascade_design_digest"
  # The `spec_cascade_round_at` moment the change's `design.md` was approved with that content; a target counts as
  # folded only once its own `design.md` is approved after it.
  ROUND_AT = "spec_cascade_round_at"


# ----------------------------------------------------------------------------------------
class AssetTypeKey:
  """
  Frontmatter keys naming what an asset is.

  Attributes:
    TYPE: The `spec_asset_type` frontmatter key — the asset's kind, declared under
      `products[<key>].asset_types` or shipped by the plugin, and resolved through
      `asset_types.py`. It decides which playbook the coordinator loads, which document the
      asset starts from, and which folder a new asset lands in.
    UNKNOWN: The `unknown` sentinel written when nobody has judged the asset's kind yet — a
      backfilled note whose folder matched no declaration, or a spawn whose router could not
      tell. The coordinator resolves it on its own wake rather than leaving it standing.
  """

  # The `spec_asset_type` frontmatter key — the asset's kind, declared under `products[<key>].asset_types` or shipped
  # by the plugin, and resolved through `asset_types.py`. It decides which playbook the coordinator loads, which
  # document the asset starts from, and which folder a new asset lands in.
  TYPE = "spec_asset_type"
  # The `unknown` sentinel written when nobody has judged the asset's kind yet — a backfilled note whose folder
  # matched no declaration, or a spawn whose router could not tell. The coordinator resolves it on its own wake
  # rather than leaving it standing.
  UNKNOWN = "unknown"


# The one shipped asset type that has no implementation at all: its report is the deliverable, so it never enters a
# release delta and keeps its own `spec_released` on the report's approval.
RESEARCH_ASSET_TYPE = "research"


# ----------------------------------------------------------------------------------------
class ReleaseKey:
  """
  Keys and names of the release asset — the product's unit of implementation.

  Attributes:
    VERSION: The `spec_version` frontmatter key on a release note, a bare SemVer string.
    INCLUDES: The `spec_includes` frontmatter key — wikilinks to the status notes of the assets the release carries.
    DEFERRED: The `spec_deferred` frontmatter key — wikilinks to the status notes of the bugs a defect's choice
      left for a later release, which no refresh of this release takes in.
    BUILD: The `spec_build` frontmatter key — the number of the release's last dispatched build, absent or 0 before
      the first.
    BUILD_AT: The `spec_build_at` frontmatter key — the ISO 8601 UTC moment of the last `Build` or `Rebuild`
      dispatch.
    REBUILD_OWED: The `spec_rebuild_owed` frontmatter key — true from the moment a further build is owed (a
      `Rebuild` tick, a report sent to the plan, an un-cancel of a `Build` job) until that build is dispatched.
    RETEST_OWED: The `spec_retest_owed` frontmatter key — true from a `Test` tick that waits for its plan, or from an
      un-cancel of a `Test` job, until the tester is dispatched.
    IMPL_BUILD: The `spec_impl_build` frontmatter key — the number of the release's last implementation build; a
      release an earlier version rebuilt for its tests alone reads it below `spec_build`.
    BUILD_CONTINUED: The `spec_build_continued` frontmatter key — the number of the build that was continued by
      itself because its report was silent about tasks of the plan.
    IMPL_BUILD_AT: The `spec_impl_build_at` frontmatter key — the ISO 8601 UTC moment of the last implementation
      build dispatch.
    TEST_DISPATCHED_AT: The `spec_test_dispatched_at` frontmatter key — the ISO 8601 UTC moment of the last `Test`
      dispatch.
    BUILD_JOB: The `spec_build_job` frontmatter key — the job id of the last `Build` dispatch, written by the
      coordinator in the dispatch commit.
    TEST_JOB: The `spec_test_job` frontmatter key — the job id of the last `Test` dispatch, written by the
      coordinator in the dispatch commit.
    VERSION_PINNED: The `spec_version_pinned` frontmatter key — true once an operator set the version outright, so a
      bump leaves it standing.
    VERSION_BASE: The `spec_version_base` frontmatter key — the version the release builds on, kept for a product
      whose version follows the release's content, because its builds overwrite the files that stated it.
    RUN_PASSING: The `spec_run_passing` frontmatter key on a release's `test-report.md` — whether the last test run
      passed, overwritten with the tests-passing gate's value on every flip of that gate.
    TAG_PREFIX: Prefix of the mirror tag of a version, written with the dots replaced by hyphens.
    ASSET_TYPE: The asset type name a release note carries in `spec_asset_type`.
    FOLDER: The reserved folder under a product root where releases live.
    ARCHIVE: The subfolder of the releases folder that holds the finished releases.
    SLUG_WIDTH: Width of a release folder's zero-padded sequence number.
  """

  # The `spec_version` frontmatter key on a release note, a bare SemVer string.
  VERSION = "spec_version"
  # The `spec_includes` frontmatter key — wikilinks to the status notes of the assets the release carries.
  INCLUDES = "spec_includes"
  # The `spec_deferred` frontmatter key — wikilinks to the status notes of the bugs a defect's choice left for a
  # later release, which no refresh of this release takes in.
  DEFERRED = "spec_deferred"
  # The `spec_build` frontmatter key — the number of the release's last dispatched build, absent or 0 before any.
  BUILD = "spec_build"
  # The `spec_build_at` frontmatter key — the ISO 8601 UTC moment of the last `Build` or `Rebuild` dispatch.
  BUILD_AT = "spec_build_at"
  # The `spec_rebuild_owed` frontmatter key — true from the moment a further build is owed (a `Rebuild` tick, a
  # report sent to the plan, an un-cancel of a `Build` job) until that build is dispatched.
  REBUILD_OWED = "spec_rebuild_owed"
  # The `spec_retest_owed` frontmatter key — true from a `Test` tick that waits for its plan, or from an un-cancel of
  # a `Test` job, until the tester is dispatched.
  RETEST_OWED = "spec_retest_owed"
  # The `spec_impl_build` frontmatter key — the number of the release's last implementation build; a release an
  # earlier version rebuilt for its tests alone reads it below `spec_build`.
  IMPL_BUILD = "spec_impl_build"
  # The `spec_build_continued` frontmatter key — the number of the build that was continued by itself because its
  # report was silent about tasks of the plan.
  BUILD_CONTINUED = "spec_build_continued"
  # The `spec_impl_build_at` frontmatter key — the ISO 8601 UTC moment of the last implementation build dispatch.
  IMPL_BUILD_AT = "spec_impl_build_at"
  # The `spec_test_dispatched_at` frontmatter key — the ISO 8601 UTC moment of the last `Test` dispatch.
  TEST_DISPATCHED_AT = "spec_test_dispatched_at"
  # The `spec_build_job` frontmatter key — the job id of the last `Build` dispatch, written by the coordinator in
  # the dispatch commit.
  BUILD_JOB = "spec_build_job"
  # The `spec_test_job` frontmatter key — the job id of the last `Test` dispatch, written by the coordinator in the
  # dispatch commit.
  TEST_JOB = "spec_test_job"
  # The `spec_version_pinned` frontmatter key — true once an operator set the version outright, so a bump leaves it
  # standing.
  VERSION_PINNED = "spec_version_pinned"
  # The `spec_version_base` frontmatter key — the version the release builds on, kept for a product whose version
  # follows the release's content, because its builds overwrite the files that stated it.
  VERSION_BASE = "spec_version_base"
  # The `spec_run_passing` frontmatter key on a release's `test-report.md` — whether the last test run passed,
  # overwritten with the tests-passing gate's value on every flip of that gate.
  RUN_PASSING = "spec_run_passing"
  # Prefix of the mirror tag of a version, written with the dots replaced by hyphens.
  TAG_PREFIX = "release/"
  # The asset type name a release note carries in `spec_asset_type`.
  ASSET_TYPE = "release"
  # The reserved folder under a product root where releases live.
  FOLDER = "releases"
  # The subfolder of the releases folder that holds the finished releases.
  ARCHIVE = "archive"
  # Width of a release folder's zero-padded sequence number.
  SLUG_WIDTH = 5


# ----------------------------------------------------------------------------------------
class AssetShelf:
  """
  Names of the folders a finished bug or change moves into, beside the ones still in work.

  Attributes:
    RELEASED: The folder of the released assets.
    CANCELLED: The folder of the cancelled assets.
    NAMES: Both names, which no asset may take as its own.
    TYPES: The asset types whose finished assets move; an alias of one moves as well.
  """

  # The folder of the released assets.
  RELEASED = "released"
  # The folder of the cancelled assets.
  CANCELLED = "cancelled"
  # Both names, which no asset may take as its own.
  NAMES = ( RELEASED, CANCELLED )
  # The asset types whose finished assets move; an alias of one moves as well.
  TYPES = ( "bug", "change" )


# ----------------------------------------------------------------------------------------
class ReleasePlanText:
  """
  The lockit keys of the list of planned releases shown in a product's releases note.

  Attributes:
    RELEASE: The heading of one release.
    CURRENT: The mark beside the current release's heading.
    EMPTY: The line of a release that holds no asset yet.
    NOT_READY: The remark on an asset that is not ready to ship yet.
    WAITS: The line naming a needed asset and the release that carries it.
    WAITS_UNPLANNED: The line naming a needed asset no release carries yet.
    NOT_READ: The line shown while the edited plan has not been read.
  """

  # The heading of one release.
  RELEASE = "release-plan.release"
  # The mark beside the current release's heading.
  CURRENT = "release-plan.current"
  # The line of a release that holds no asset yet.
  EMPTY = "release-plan.empty"
  # The remark on an asset that is not ready to ship yet.
  NOT_READY = "release-plan.not-ready"
  # The line naming a needed asset and the release that carries it.
  WAITS = "release-plan.waits"
  # The line naming a needed asset no release carries yet.
  WAITS_UNPLANNED = "release-plan.waits-unplanned"
  # The line shown while the edited plan has not been read.
  NOT_READ = "release-plan.not-read"


# ----------------------------------------------------------------------------------------
class ReleasePlanKey:
  """
  Names of a product's release plan: its file, its stored conditions and the keys of one rule.

  Attributes:
    FILE: The plan's file name inside the releases folder.
    ICON: The icon the plan is painted with.
    COLOR: The colour paired with the icon.
    STATE_TEMPLATE: The name of the tracked state file, completed with the release owner's product key.
    PRODUCT: The stored release owner's product key.
    DIGEST: The stored digest of the text the conditions were translated from.
    RELEASES: The stored list of described releases.
    ANSWERS: The stored answers of the operator about single assets.
    RELEASE: The release number of one described release.
    LINES: The numbers of the plan's lines describing one release.
    RULES: The rules of one described release.
    RULE_ASSET: The rule condition naming one asset by its token.
    RULE_TYPE: The rule condition naming an asset type.
    RULE_UNDER: The rule condition naming a folder the asset lies under.
    RULE_ALL: The rule condition that holds for any asset.
    RULE_EXCEPT: The asset tokens a rule never takes.
  """

  # The plan's file name inside the releases folder.
  FILE = "plan.md"
  # The icon the plan is painted with.
  ICON = "LiMap"
  # The colour paired with the icon.
  COLOR = "#94a3b8"
  # The name of the tracked state file, completed with the release owner's product key.
  STATE_TEMPLATE = "lazy-spec.release-plan.{product}.json"
  # The stored release owner's product key.
  PRODUCT = "product"
  # The stored digest of the text the conditions were translated from.
  DIGEST = "plan_digest"
  # The stored list of described releases.
  RELEASES = "releases"
  # The stored answers of the operator about single assets.
  ANSWERS = "answers"
  # The release number of one described release.
  RELEASE = "release"
  # The numbers of the plan's lines describing one release.
  LINES = "lines"
  # The rules of one described release.
  RULES = "rules"
  # The rule condition naming one asset by its token.
  RULE_ASSET = "asset"
  # The rule condition naming an asset type.
  RULE_TYPE = "type"
  # The rule condition naming a folder the asset lies under.
  RULE_UNDER = "under"
  # The rule condition that holds for any asset.
  RULE_ALL = "all"
  # The asset tokens a rule never takes.
  RULE_EXCEPT = "except"


# ----------------------------------------------------------------------------------------
class RequiresKey:
  """
  Frontmatter keys recording which assets of other products a feature cannot work without, and its job's pieces.

  Attributes:
    REQUIRES: The `spec_requires` key: wikilinks to the status notes of the needed assets.
    CHECKED_TEXT: The `spec_requires_text` key: the digest of the start document's text the answer was found for.
    EXPERT: The expert the search is dispatched to.
    KIND: The request kind the search's payload carries.
    PROTOCOL: The protocol reference the search's expert reads.
    DEDUP_SUFFIX: The suffix the job's dedup key puts after the document's path.
    RESULT: The result file the expert writes into its job's `result/`.
  """

  # The `spec_requires` key: wikilinks to the status notes of the needed assets.
  REQUIRES = "spec_requires"
  # The `spec_requires_text` key: the digest of the start document's text the answer was found for.
  CHECKED_TEXT = "spec_requires_text"
  # The expert the search is dispatched to.
  EXPERT = "spec.coherence-checker"
  # The request kind the search's payload carries.
  KIND = "requires"
  # The protocol reference the search's expert reads.
  PROTOCOL = "lazycortex-specs:lazy-spec.requires-protocol"
  # The suffix the job's dedup key puts after the document's path.
  DEDUP_SUFFIX = ":requires"
  # The result file the expert writes into its job's `result/`.
  RESULT = "requires.json"


# ----------------------------------------------------------------------------------------
class ReleaseConfigKey:
  """
  Keys of the `release` section of a product record in `lazy.settings.json`.

  Attributes:
    SECTION: The section key on the product record.
    IMPLEMENTER: The expert key that drives a release build.
    SPECIALISTS: The per-role overrides of the product's derived specialist list.
    VERSION_FILES: Repo-relative paths of the files that state the product's version.
    VERSION_SCHEME: How the version of a release is formed, one of `VersionSchemeKind`.
  """

  # The section key on the product record.
  SECTION = "release"
  # The expert key that drives a release build.
  IMPLEMENTER = "implementer"
  # The per-role overrides of the product's derived specialist list.
  SPECIALISTS = "specialists"
  # Repo-relative paths of the files that state the product's version.
  VERSION_FILES = "version_files"
  # How the version of a release is formed, one of `VersionSchemeKind`.
  VERSION_SCHEME = "version_scheme"


# ----------------------------------------------------------------------------------------
class VersionSchemeKind(StrEnum):
  """
  How a product forms the version of its releases.

  Attributes:
    NUMBERS: The version is composed of an inherited first number, the release number and the build number.
    DELTA: The version is raised over the previous one by what the release contains.
  """

  NUMBERS = "numbers"
  DELTA = "delta"


# ----------------------------------------------------------------------------------------
class MemberBuildState(StrEnum):
  """
  How an included asset stands against the release's last implementation build.

  Attributes:
    BUILT: The build carried the asset's approved change.
    REAPPROVED: The asset's change was approved again after the build.
    UNBUILT: The asset never had an approved change for the build to carry.
  """

  BUILT = "built"
  REAPPROVED = "reapproved"
  UNBUILT = "unbuilt"


# ----------------------------------------------------------------------------------------
class BuildRegistryKey:
  """
  Keys and names of a release's build registry, the `.state/` file that records every build of one release.

  Attributes:
    FILE_TEMPLATE: The registry file name pattern, with the product key and the release folder name as placeholders.
    BRANCH_TEMPLATE: The build branch name pattern, with the product key, the release folder name and the build
      number as placeholders.
    PRODUCT: The registry's product key.
    RELEASE: The registry's release folder name.
    BUILDS: The registry's list of build records, oldest first.
    BUILD: A record's build number, the value the build wrote into `spec_build`.
    BRANCH: A record's branch name.
    BRANCH_FROM: A record's start point — the branch the build started from, or null for the base branch.
    OUTCOME: A record's outcome, one of `BuildOutcomeKind`.
    DELETED: A record's flag that its branch is gone from git.
    MERGED: A record's flag that `prune` deleted its branch because the branch was merged into the base branch.
    DISCARDED: A record's flag that the operator threw the build's work away; an absent flag reads as false.
  """

  # The file name pattern under `.state/`, the product key and the release folder name as its placeholders.
  FILE_TEMPLATE = "lazy-spec.builds.{product}.{release}.json"
  # The pattern of a build's branch name, the product key, the release folder name and the build number its
  # placeholders.
  BRANCH_TEMPLATE = "spec/{product}/releases/{release}/build-{build}"
  # The registry's product key.
  PRODUCT = "product"
  # The registry's release folder name.
  RELEASE = "release"
  # The registry's list of build records, oldest first.
  BUILDS = "builds"
  # A record's build number, the value the build wrote into `spec_build`.
  BUILD = "build"
  # A record's branch name.
  BRANCH = "branch"
  # A record's start point: the branch the build started from, or null for the base branch.
  BRANCH_FROM = "branch_from"
  # A record's outcome, one of `BuildOutcomeKind`.
  OUTCOME = "outcome"
  # A record's flag that its branch is gone from git.
  DELETED = "deleted"
  # A record's flag that `prune` deleted its branch because the branch was merged into the base branch.
  MERGED = "merged"
  # A record's flag that the operator threw the build's work away; an absent flag reads as false.
  DISCARDED = "discarded"


# ----------------------------------------------------------------------------------------
class BuildOutcomeKind(StrEnum):
  """
  How one build of a release ended, as its build registry records it.

  Attributes:
    OPEN: The build has started and no outcome has been recorded for it.
    ACCEPTED: The build's result was accepted.
    REJECTED: The build's result was rejected and a later build replaces it.
    FAILED: The build failed; its branch is kept and continued by the next build unless its work is discarded.
  """

  OPEN = "open"
  ACCEPTED = "accepted"
  REJECTED = "rejected"
  FAILED = "failed"


# ----------------------------------------------------------------------------------------
class HaltReason:
  """
  Halt-reason building blocks passed to the halt-asset primitive.

  These are short natural-English clauses naming what went wrong, not full
  sentences — the caller wraps them into the final `spec_halted`-callout /
  History-line text (which inserts the reason verbatim, so an internal slug
  would otherwise render raw to the operator). `JOB_DIED` and `LANDING_REFUSED`
  are format templates rather than bare phrases and carry the job's id, so they
  reach the callout only: the History line of such a halt has a wording of its
  own (`HistoryEvent.HALTED_JOB_DIED`, `HistoryEvent.HALTED_LANDING_REFUSED`).

  Attributes:
    JOB_DIED: An expert job's bundle carried a `DEAD` marker; format template
      taking `job_id` and `label`.
    LANDING_REFUSED: A finished job's result could not be put in place; format
      template taking `job_id`, `label` and `reason`.
    MERGE_CONFLICT: A cascade job reported a merge conflict while folding its
      result into the target document.
    PLAN_DROP_PARTIAL: A step that drops an asset's documents failed partway or could not confirm its running job
      cancelled, or the target of a change's cascade vanished; the asset's state is left half-done.
    GATE_PRECEDENCE: The doctor found a gate flipped true out of the
      documented precedence order.
  """

  # An expert job's bundle carried a `DEAD` marker; format template taking `job_id` and `label`.
  JOB_DIED = "job {job_id} ({label}) died"
  # A finished job's result could not be put in place; format template taking `job_id`, `label` and `reason`.
  LANDING_REFUSED = "job {job_id} ({label}) finished but its result was not landed: {reason}"
  # A cascade job reported a merge conflict while folding its result into the target document.
  MERGE_CONFLICT = "change delta could not be applied cleanly to the feature docs"
  # A step that drops an asset's documents failed partway or could not confirm its running job cancelled, or the
  # target of a change's cascade vanished; the asset's state is left half-done.
  PLAN_DROP_PARTIAL = "plan drop left the asset half-cleaned"
  # The doctor found a gate flipped true out of the documented precedence order.
  GATE_PRECEDENCE = "later gate true while an earlier gate is false"


# ----------------------------------------------------------------------------------------
class UpstreamRole:
  """
  `spec_role` value for an upstream unit's own folder-note, declared into the closed
  `spec_role` vocabulary the same way `SpecValue.ROLE_REQUEST` and `coordinator_dispatch`'s
  status-note role are.

  Attributes:
    UNIT: The `spec_role` value marking a file as an upstream unit's own note — distinct
      from any canon folder-note the mirrored `source/` tree may itself carry.
    SOURCE: The `spec_role` value marking a file as one configured source's own repo-level
      folder-note (`upstream/<repo-key>/<repo-key>.md`) — fetch status plus a live
      Dataview summary of its units, distinct from any one unit's own note.
  """

  # The `spec_role` value marking a file as an upstream unit's own note — distinct from any canon folder-note the
  # mirrored `source/` tree may itself carry.
  UNIT = "upstream-unit"
  # The `spec_role` value marking a file as one configured source's own repo-level folder-note (`upstream/<repo-
  # key>/<repo-key>.md`) — fetch status plus a live Dataview summary of its units, distinct from any one unit's
  # own note.
  SOURCE = "upstream-source"
