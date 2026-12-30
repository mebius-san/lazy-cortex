"""
Names the modules of the lazycortex-pilot plugin share: frontmatter keys, statuses, tags and error-ledger tokens.
"""
from __future__ import annotations

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The suffix of every document the plugin works on
MD_SUFFIX = ".md"
# The lead character of a hidden file or folder
HIDDEN_PREFIX = "."
# The YAML spelling of a true flag
BOOL_TRUE = "true"
# The language every text exists in, and the one with a plural rule of its own
LANG_EN = "en"
LANG_RU = "ru"
# How undecodable output of a subprocess is read: replaced, so odd output never raises
DECODE_ERRORS = "replace"
# The exit code of a verb whose argument or settings are refused
EXIT_REFUSED = 2
# The exit code of a worker that was asked to stop
EXIT_TERMINATED = 143
# The folder of this plugin's own documents
PILOT_DIR = "pilot"


# ----------------------------------------------------------------------------------------
class DocKey:
  """
  Frontmatter keys the plugin reads and writes on requests and upstream notes.

  Attributes:
    ROLE: The role a document plays.
    REQUEST_STATUS: A request's place in its life.
    REQUEST_CLASS: What kind of work a request asks for.
    LANGUAGE: The language of one document.
    SOURCE_REQUESTS: The requests a catalog document grew from.
  """

  # The role a document plays
  ROLE = "spec_role"
  # A request's place in its life
  REQUEST_STATUS = "request_status"
  # What kind of work a request asks for
  REQUEST_CLASS = "request_class"
  # The language of one document
  LANGUAGE = "spec_language"
  # The requests a catalog document grew from
  SOURCE_REQUESTS = "spec_source_requests"


# ----------------------------------------------------------------------------------------
class DocRole:
  """
  Values of the role key on the documents this plugin owns.

  Attributes:
    REQUEST: A request.
    UPSTREAM_UNIT: The note of one mirrored upstream unit.
  """

  # A request
  REQUEST = "request"
  # The note of one mirrored upstream unit
  UPSTREAM_UNIT = "upstream-unit"


# ----------------------------------------------------------------------------------------
class RequestStatus:
  """
  Values of a request's status.

  Attributes:
    DRAFT: Waiting for a decision.
    ACCEPTED: Applied to the catalog.
    REJECTED: Turned down.
    ALL: Every status, in the order a summary shows them.
    TERMINAL: The statuses that close a request.
  """

  # Waiting for a decision
  DRAFT = "draft"
  # Applied to the catalog
  ACCEPTED = "accepted"
  # Turned down
  REJECTED = "rejected"
  # Every status, in the order a summary shows them
  ALL = ( DRAFT, ACCEPTED, REJECTED )
  # The statuses that close a request
  TERMINAL = frozenset({ ACCEPTED, REJECTED })


# The class of a request nobody has judged yet
CLASS_UNKNOWN = "unknown"
# The family prefix of the mirror tags; a request carries exactly one of them
REQUEST_TAG_PREFIX = "request/"


# ----------------------------------------------------------------------------------------
class ReviewKey:
  """
  Frontmatter keys the review plugin writes on a document under review.

  Attributes:
    ACTIVE: Whether the document is under review.
    ROUND: The number of the current round.
    APPROVED: Whether the operator approved the document.
    PHASE: The phase the review is in.
    MAIN_DONE: The main reviewers that have finished.
    RESULT: What the finished review decided.
  """

  # Whether the document is under review
  ACTIVE = "review_active"
  # The number of the current round
  ROUND = "review_round"
  # Whether the operator approved the document
  APPROVED = "review_approved"
  # The phase the review is in
  PHASE = "review_phase"
  # The main reviewers that have finished
  MAIN_DONE = "review_main_done"
  # What the finished review decided
  RESULT = "review_result"


# ----------------------------------------------------------------------------------------
class PluginErrorCause:
  """
  Stable cause tokens this plugin reports to the core error ledger.

  Attributes:
    ICON_REPAINT_FAILED: A best-effort icon repaint of the notes a commit carries failed; the commit went ahead
      without it.
    UPSTREAM_SYNC_FAILED: The sync of one upstream unit's source reported an error; the unit was left as it was.
  """

  # A best-effort icon repaint of the notes a commit carries failed; the commit went ahead without it
  ICON_REPAINT_FAILED = "icon-repaint-failed"
  # The sync of one upstream unit's source reported an error; the unit was left as it was
  UPSTREAM_SYNC_FAILED = "upstream-sync-failed"


# ----------------------------------------------------------------------------------------
class PluginIncident:
  """
  Error-ledger incident keys this plugin opens; one ending with a colon is followed by its subject.

  Attributes:
    ICON_REPAINT: The icons of a commit's notes could not be repainted.
    UPSTREAM_SYNC: An upstream unit could not be synced; followed by the unit.
  """

  # The icons of a commit's notes could not be repainted
  ICON_REPAINT = "pilot-icon-repaint"
  # An upstream unit could not be synced; followed by the unit
  UPSTREAM_SYNC = "pilot-upstream-sync:"
