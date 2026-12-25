"""
Recheck of the error-ledger incidents this plugin opened: close each one whose cause is gone.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final

  from collections.abc import Callable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import candidates as _candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import dispatch as _dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import domains as _domains  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import link_fingerprints as _link_fingerprints  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import relink as _relink  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scope as _scope  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import structure as _structure  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import term_links as _term_links  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import terms as _terms  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import terms_migrate as _terms_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from textfile import TextFile  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# Keys of the recheck's report.
KEY_CLOSED: Final = "closed"
KEY_REQUEUED: Final = "requeued"
KEY_ESCALATED: Final = "escalated"
KEY_FAILED: Final = "failed"

# Separator between the parts of an incident key.
_KEY_SEP = ":"
# Key of a wiki scope's mirror block.
_CFG_MIRROR = "mirror"
# Key of the document globs of a terms scope.
_CFG_PATHS = "paths"
# Key a curator job queued by a recheck is deduplicated under, followed by the scope and the document.
_RECHECK_DEDUP_PREFIX = "terms-recheck:"
# The part of an escalated incident that says what the operator can do; the document follows it.
_MSG_ESCALATED = (
  "{doc}: a second terms-curator pass left this open: {detail}. "
  "Edit the document, or queue another pass with `lazycortex-wiki terms-sweep --dispatch {doc}`"
)
# The most characters of the curator's own detail an escalated incident repeats, so the ledger keeps the action.
_DETAIL_MAX = 200


# ----------------------------------------------------------------------------------------
class IncidentRecheck:
  """
  Pass over the incidents this plugin still holds open in the core error ledger.

  One instance serves one repository; it settles each incident it can and says what became of the others.

  Responsibilities:
    - Close the incidents whose cause is gone.
    - Queue one more terms-curator job for a document whose incidents only a curator can settle.
    - Hand to the operator an incident that the further job left open.
  """

  # Domain(wiki.incidents):
  # # An incident outlives its cause only until the next daily pass
  # An incident is closed by the work that opened it, once that work succeeds. Some of that work never runs again: a
  # scope is removed, a document is deleted, or a verb is run only by hand. A daily pass therefore looks at every
  # incident of the wiki still open and closes each one whose cause is gone, whoever opened it. An incident of a
  # removed scope, or of a document its dictionary no longer serves, has lost its subject and closes. A condition
  # that can be observed directly, such as a file name git cannot hand over as text, is observed again. A condition
  # that another scheduled pass judges anyway is left to that pass.
  #
  # An error of the terms curator over one document has no such pass, because the curator reads a document only when
  # it changes. The document therefore gets one more curator job although nothing in it changed. If that job leaves
  # the incident open too, the incident is handed to the operator with the action that helps, and no further job is
  # queued. A document under review waits, since the curator may not edit it until its review ends.

  def __init__(self, *, repo: Path, core: _dispatch.CoreDispatch) -> None:
    """
    Bind the recheck to one repository.

    Args:
      repo: Absolute repository root.
      core: Bridge to core's error ledger and job queue.
    """
    # the repository and the door to core
    self._repo = repo
    self._core = core

    # the wiki scopes and the terms settings as read once for the run
    self._scopes: dict = {}
    self._terms: _terms_migrate.TermsSettings | None = None

    # the check of each kind, by the exact key or by the prefix it folds under: true when the cause is gone
    self._checks: dict[str, Callable[[str], bool]] = {
      core.INCIDENT_RETIRE_PREFIX:           self._is_retire_answered,
      core.INCIDENT_TERMS_NAMES_PREFIX:      self._is_terms_listing_whole,
      core.INCIDENT_DOMAIN_CODE:             self._is_domain_tree_off,
      core.INCIDENT_DOMAIN_DICTIONARY:       self._is_domain_tree_off,
      core.INCIDENT_DOCTOR_DOMAINS:          self._is_domain_tree_off,
      core.INCIDENT_RELINK_PREFIX:           self._is_scope_gone,
      core.INCIDENT_RELINK_PLAN_PREFIX:      self._is_relink_plan_whole,
      core.INCIDENT_MIRROR_PREFIX:           self._is_mirror_gone,
      core.INCIDENT_DOCTOR_MIRROR_PREFIX:    self._is_mirror_gone,
      core.INCIDENT_LINK_FINGERPRINT_PREFIX: self._is_fingerprint_store_writable,
      core.INCIDENT_LINK_RECALL_PREFIX:      self._is_link_recall_running,
      core.INCIDENT_STRUCTURE_NAMES:         self._is_structure_listing_whole,
      core.INCIDENT_RELINK_STATUS:           self._is_status_readable,
    }

    # the kinds held by one document of a terms scope, judged together because one curator job answers them all
    self._document_kinds = (
      core.INCIDENT_TERMS_PREFIX, core.INCIDENT_TERMS_BATCH_PREFIX, core.INCIDENT_TERMS_LEGACY_PREFIX,
    )

  def run_all(self) -> dict[str, list[str]]:
    """
    Recheck every waiting incident of this plugin.

    Guarantees:
      - Only an incident whose key folds under an `INCIDENT_*` constant of `CoreDispatch` is ever closed or
        reported; any other incident of the ledger is left as it stands.
      - One incident whose recheck fails never stops the others: it is named under `failed` with the reason and
        stays open.

    Notes:
      - Reads the core error ledger; with nothing waiting it does nothing more.
      - May close incidents, queue terms-curator jobs, report incidents to the operator, run `git` and core
        subprocesses, and rewrite a scope's link-fingerprint store with the entries it holds.

    Returns:
      Lists under `closed`, `requeued` and `escalated` holding incident keys, and under `failed` holding
      `<key>: <reason>` entries.

    Raises:
      RuntimeError: When the ledger cannot be listed because core exits non-zero.
      OSError: When core cannot be started or the settings cannot be read.
      ValueError: When core's ledger listing is not valid JSON text or is not a JSON array.
    """

    # Contract:
    # Only an incident whose key folds under an `INCIDENT_*` constant of `CoreDispatch` is ever closed or reported;
    # any other incident of the ledger is left as it stands. One incident whose recheck fails NEVER stops the others:
    # it is named under `failed` with the reason and stays open.

    report: dict[str, list[str]] = { KEY_CLOSED: [], KEY_REQUEUED: [], KEY_ESCALATED: [], KEY_FAILED: [] }

    # the records are listed before the ledger, so one written later is never taken for a leftover
    marks = self._core.find_open_marks(self._repo)
    rows = { str(row[self._core.ROW_INCIDENT]): row for row in self._core.query_waiting_incidents(self._repo) }

    # a record whose incident the ledger no longer holds is a leftover of somebody else's close
    self._core.forget_closed_incidents(self._repo, marks, set(rows))

    # guard: with nothing waiting no settings are read, and no document needs its further job remembered
    if not rows:
      self._core.forget_requeued_documents(self._repo, set())
      return report

    # the settings every check consults
    self._scopes = _scope.ScopeResolver(repo = self._repo).load_scopes()
    self._terms = _terms_migrate.TermsSettings.read(self._repo)

    # the incidents of one document wait for each other; every other one is judged alone
    documents: dict[tuple[str, str], list[str]] = {}
    for key in rows:
      prefix = self._prefix_of(key)
      if prefix in self._document_kinds:
        scope_id, _, rel = key[len(prefix):].partition(_KEY_SEP)
        documents.setdefault(( scope_id, rel ), []).append(key)
        continue

      # guard: another plugin's incident is not this pass's to judge
      if ( check := self._checks.get(prefix) ) is None:
        continue

      # one check that fails leaves its incident open and names it
      try:
        if check(key[len(prefix):]):
          self._close(key, report)
      # waiver: a check lists, reads and probes across the repository and core; a narrower list would let whichever
      # fault it misses keep every later incident unchecked
      except Exception as error:  # pylint: disable=broad-exception-caught
        report[KEY_FAILED].append(f"{key}: {type(error).__name__}: {error}")

    # each document of a terms scope, with every incident it holds
    for ( scope_id, rel ), keys in documents.items():
      # one document that fails leaves its incidents open and names them
      try:
        self._recheck_document(scope_id, rel, { key: rows[key] for key in keys }, report)
      # waiver: same boundary as above — one document must not keep the others unchecked
      except Exception as error:  # pylint: disable=broad-exception-caught
        open_keys = [ key for key in keys if key not in report[KEY_CLOSED] ]
        report[KEY_FAILED].extend(f"{key}: {type(error).__name__}: {error}" for key in open_keys)

    # a document with nothing left open may be given a further job again the next time it fails
    closed = set(report[KEY_CLOSED])
    self._core.forget_requeued_documents(self._repo, {
      self._dedup_key(scope_id, rel)
      for ( scope_id, rel ), keys in documents.items() if not closed.issuperset(keys)
    })
    return report

  @staticmethod
  def _dedup_key(scope_id: str, rel: str) -> str:
    """
    Return the key a document's one more curator job is queued under.

    Args:
      scope_id: Terms scope id.
      rel: Repo-relative path of the document.

    Returns:
      The dedup key.
    """
    return f"{_RECHECK_DEDUP_PREFIX}{scope_id}{_KEY_SEP}{rel}"

  def _prefix_of(self, key: str) -> str:
    """
    Return the kind an incident key folds under: the whole key of a single-key kind, or its prefix.

    Args:
      key: Incident key.

    Returns:
      The key itself when a check is registered for it whole, otherwise the key up to and including its first `:`.
    """
    # a kind with one key is named by it whole; any other by everything up to its first separator
    return key if key in self._checks else key.partition(_KEY_SEP)[0] + _KEY_SEP

  def _close(self, key: str, report: dict[str, list[str]]) -> None:
    """
    Close one incident and note it in the report.

    Args:
      key: Incident key.
      report: The run's report; the key goes under `closed`, or under `failed` when core did not take the close.
    """
    # a close core did not take leaves the incident open for the next pass
    if self._core.close_incident(self._repo, key):
      report[KEY_CLOSED].append(key)
    else:
      report[KEY_FAILED].append(f"{key}: core did not take the close")

  def _recheck_document(self,
                        scope_id: str,
                        rel: str,
                        rows: dict[str, dict],
                        report: dict[str, list[str]]) -> None:
    """
    Close the incidents of one document whose cause is gone, and move the rest on.

    Incidents that stay open get one more terms-curator job for the document, and once that job left them open
    the operator is told. A document under review, one that is not valid UTF-8, and a checkout whose queue does not
    reach the daemon leave them waiting.

    Notes:
      - May close incidents, queue a terms-curator job, remember the document as requeued and report to the error
        ledger.

    Args:
      scope_id: Terms scope the incidents name.
      rel: Repo-relative path of the document.
      rows: The document's waiting ledger rows, by incident key.
      report: The run's report; what became of each incident is added to it.

    Raises:
      OSError: When the document or an incident record cannot be read or written.
      RuntimeError: When a core call fails.
    """
    # guard: a document the scope's curator no longer serves has nobody left to settle its incidents
    served = self._is_document_served(scope_id, rel)
    if served is False:
      for key in rows:
        self._close(key, report)
      return

    # guard: a document that cannot be read as text is judged once it can be
    if served is None:
      return

    # the incidents whose cause the text no longer holds close without the curator
    text = TextFile(path = self._repo / rel).read()
    waiting: list[str] = []
    for key in rows:
      if self._is_text_settled(key, text):
        self._close(key, report)
      else:
        waiting.append(key)

    # guard: every incident is settled, or the curator may not edit the document until its review ends
    if not waiting or _terms.REVIEW_ACTIVE_RE.search(_terms.split_frontmatter(text)[0]):
      return

    # a job of an earlier pass that has not finished is waited for
    dedup_key = self._dedup_key(scope_id, rel)
    if dedup_key in self._core.query_unfinished_dedup_keys(
      repo = self._repo, expert = self._core.EXPERT_TERMS_CURATOR,
    ):
      return

    # the document's one more job
    if not self._core.is_document_requeued(self._repo, dedup_key):
      # guard: this checkout's queue does not reach the daemon, whose own checkout rechecks its own ledger
      verdict = self._core.query_daemon_run_here(self._repo)
      if verdict.get(_terms_migrate.RUN_HERE_STATE) not in _terms_migrate.STATES_QUEUE:
        return
      self._core.dispatch_terms_curator(repo = self._repo, files = [ rel ], dedup_key = dedup_key)
      self._core.mark_document_requeued(self._repo, dedup_key)
      report[KEY_REQUEUED] += waiting
      return

    # the second pass left it open too: the operator is told once what helps
    for key in waiting:
      if rows[key].get(self._core.ROW_CAUSE) == self._core.CAUSE_TERMS_OPERATOR_NEEDED:
        continue
      self._core.report_open(
        self._repo, cause = self._core.CAUSE_TERMS_OPERATOR_NEEDED, incident = key,
        detail = _MSG_ESCALATED.format(doc = rel, detail = str(rows[key].get(self._core.ROW_DETAIL))[:_DETAIL_MAX]),
      )
      report[KEY_ESCALATED].append(key)

  def _is_document_served(self, scope_id: str, rel: str) -> bool | None:
    """
    Tell whether a terms scope's curator still reads a document.

    Args:
      scope_id: Terms scope id.
      rel: Repo-relative path of the document.

    Returns:
      `True` when the scope's curator reads the document, `False` when it does not or the scope serves nothing, and
      `None` when the document is not valid UTF-8.
    """
    # guard: the scope is gone, or serves nothing
    served = self._terms.find_all_served() if self._terms is not None else []
    if scope_id not in { served_id for served_id, _, _ in served }:
      return False

    # the sweep's own listing decides which documents a scope's curator reads
    sweep = _terms_migrate.TermsSweep(repo = self._repo, settings = self._terms)
    if rel in sweep.read_documents([ rel ], scope = scope_id)[scope_id]:
      return True
    return None if rel in sweep.undecodable else False

  def _is_text_settled(self, key: str, text: str) -> bool:
    """
    Tell whether a document's text no longer holds what one of its incidents was opened for.

    Args:
      key: Incident key of the document.
      text: The document's current text.

    Returns:
      `True` when the text alone shows the cause is gone; `False` when the cause still stands or only the curator can
      tell.
    """
    # an old terms section with no term line left has nothing unsettled
    if key.startswith(self._core.INCIDENT_TERMS_LEGACY_PREFIX):
      return not _term_links.find_all_legacy_terms(text)

    # a refused operation is settled once every fragment it was refused over is gone; without any only the curator
    # can tell
    fragments = self._core.read_incident_evidence(self._repo, key)
    return bool(fragments) and not any(fragment.casefold() in text.casefold() for fragment in fragments)

  def _is_retire_answered(self, expert: str) -> bool:
    """
    Tell whether core retires finished jobs of an expert again.

    Args:
      expert: Expert name the incident names.

    Returns:
      `True` when core takes the call.

    Raises:
      RuntimeError: When core exits non-zero.
    """
    # a retire under a key no job holds changes nothing and proves the call works; one that fails raises
    self._core.probe_retire(self._repo, expert)
    return True

  def _is_terms_listing_whole(self, scope_id: str) -> bool:
    """
    Tell whether a terms scope is gone or lists its documents with no name left out.

    Args:
      scope_id: Terms scope id.

    Returns:
      `True` when the scope is gone or its listing skips no name, `False` otherwise.
    """
    # guard: the scope is gone
    if self._terms is None or ( cfg := self._terms.scopes.get(scope_id) ) is None:
      return True

    # a fresh listing of the scope's documents
    skipped: list[str] = []
    paths = cfg.get(_CFG_PATHS)
    globs = [ glob for glob in paths if isinstance(glob, str) ] if isinstance(paths, list) else []
    _terms_migrate.list_documents(self._repo, globs, skipped = skipped)
    return not skipped

  def _is_domain_tree_off(self, _rest: str) -> bool:
    """
    Tell whether no domain tree is configured; with one its own scheduled passes judge the incident.

    Args:
      _rest: Unused.

    Returns:
      `True` when no domain tree is configured, `False` otherwise.
    """
    return _domains.DomainConfig.load(self._repo) is None

  def _is_scope_gone(self, scope_id: str) -> bool:
    """
    Tell whether a wiki scope is no longer configured.

    Args:
      scope_id: Wiki scope id.

    Returns:
      `True` when no scope of that id is configured, `False` otherwise.
    """
    return scope_id not in self._scopes

  def _is_mirror_gone(self, scope_id: str) -> bool:
    """
    Tell whether a wiki scope is gone or no longer mirrors anything.

    Args:
      scope_id: Wiki scope id.

    Returns:
      `True` when the scope is gone or mirrors nothing, `False` otherwise.
    """
    return not self._scopes.get(scope_id, {}).get(_CFG_MIRROR)

  def _is_relink_plan_whole(self, scope_id: str) -> bool:
    """
    Tell whether a wiki scope is gone or plans its relink with no name left out.

    Args:
      scope_id: Wiki scope id.

    Returns:
      `True` when the scope is gone or its relink plan skips no name, `False` otherwise.
    """
    # guard: the scope is gone
    if self._is_scope_gone(scope_id):
      return True

    # a fresh plan; it writes nothing
    planner = _relink.RelinkPlanner(repo = self._repo, scope_id = scope_id, cfg = self._scopes[scope_id])
    planner.plan()
    return not planner.skipped_names

  def _is_fingerprint_store_writable(self, scope_id: str) -> bool:
    """
    Tell whether a wiki scope is gone or its fingerprint store takes a write.

    Notes:
      - Rewrites the scope's fingerprint store with the entries it holds.

    Args:
      scope_id: Wiki scope id.

    Returns:
      `True` when the scope is gone or the store is written, `False` when the write fails.
    """
    # guard: the scope is gone
    if self._is_scope_gone(scope_id):
      return True

    # forgetting a node that has no record rewrites the store with the entries it holds
    try:
      _link_fingerprints.LinkFingerprintStore(repo = self._repo, scope_id = scope_id).record("", None)
    except OSError:
      return False
    return True

  def _is_link_recall_running(self, scope_id: str) -> bool:
    """
    Tell whether a wiki scope is gone, holds no node, or computes a node's link shortlist.

    Args:
      scope_id: Wiki scope id.

    Returns:
      `True` when the scope is gone, holds no node, or one node's shortlist is computed; `False` when that
      computation fails on a file or a value.
    """
    # guard: the scope is gone, or has no node a shortlist could be computed for
    nodes = [] if self._is_scope_gone(scope_id) else (
      _scope.ScopeResolver(repo = self._repo).find_all_nodes(self._scopes[scope_id])
    )
    if not nodes:
      return True

    # one node's shortlist proves the computation works again
    try:
      _candidates.CandidateFinder.from_default_sources(
        self._repo, self._scopes[scope_id], scope_id,
      ).find_all_candidates(nodes[0])
    except ( OSError, ValueError ):
      return False
    return True

  def _is_structure_listing_whole(self, _rest: str) -> bool:
    """
    Tell whether no structure map is configured or its tracked files are listed with no name left out.

    Args:
      _rest: Unused.

    Returns:
      `True` when no structure map is configured or the listing skips no name, `False` otherwise.
    """
    # guard: no structure map is configured
    watch = _structure.StructureWatch(repo = self._repo)
    if not watch.is_configured():
      return True

    # a fresh listing of the described tree
    profiles = _structure.StructureProfiles(watch = watch)
    profiles.resolve_all()
    return not profiles.skipped_names

  def _is_status_readable(self, _rest: str) -> bool:
    """
    Tell whether git reads the working tree's status.

    Args:
      _rest: Unused.

    Returns:
      `True` when `git status` exits zero, `False` otherwise.
    """
    done = subprocess.run(
      [ "git", "status", "--porcelain", "-z", "--untracked-files=all" ],
      cwd = str(self._repo), capture_output = True, check = False,
    )
    return done.returncode == 0
