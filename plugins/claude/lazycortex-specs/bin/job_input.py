"""
Logic behind the `lazycortex-specs job-input` verb.

The verb assembles the input of a job the spec coordinator dispatches itself: the expert, the source and context
paths, the inline context files, the payload and the protocols of a release's `Build`, of its `Test`, of a
continuation of either, and of a change's cascade job into one of its targets, in the shape of a `dispatch-job`
bundle. The coordinator decides whether the job is dispatched and may add paths of its own; it can remove nothing
the verb assembled.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import build_gaps  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folder_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_split  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import bug_candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import build_registry  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_rules  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_version  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import report_builds  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import version_files  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    BuildOutcomeKind, BuildRegistryKey, CascadeLabel, Gate, ReleaseKey, ReviewResultValue, SiblingDoc, SpecKey,
    SpecTargetsKey, Stage, StageKey,
)


# The two release job labels the verb answers for.
LABEL_BUILD = "Build"
LABEL_TEST = "Test"

# The three cascade job labels the verb answers for.
_CASCADE_LABELS = ( CascadeLabel.DESIGN, CascadeLabel.CHECK, CascadeLabel.TEST_PLAN )

# The frontmatter key naming the review type of a catalog document.
_DOC_TYPE_KEY = "spec_doc_type"

# The job kind of each label, as `job-rules` names it, and the review class of each label's result document.
_RULE_KINDS = { LABEL_BUILD: "build", LABEL_TEST: "test" }
_RESULT_CLASSES = { LABEL_BUILD: "code-report", LABEL_TEST: "test-report" }
_RESULT_DOCS = { LABEL_BUILD: SiblingDoc.CODE_REPORT, LABEL_TEST: SiblingDoc.TEST_REPORT }

# The protocol references a release job names beside the list read from the settings.
_BUILD_PROTOCOL = "lazycortex-specs:lazy-spec.build-job"
_TEST_PROTOCOL = "lazycortex-specs:lazy-spec.test-job"
_SIGNALS_PROTOCOL = "lazycortex-core:lazy-core.markdown-expert-signals"
_WORK_JOURNAL_PROTOCOL = "lazycortex-experts:lazy-experts.work-journal-job"
# The job's own protocol, handed over as text, and the references it names beside it.
_OWN_PROTOCOLS = { LABEL_BUILD: _BUILD_PROTOCOL, LABEL_TEST: _TEST_PROTOCOL }
_NAMED_PROTOCOLS = {
  LABEL_BUILD: ( _SIGNALS_PROTOCOL, _WORK_JOURNAL_PROTOCOL ),
  LABEL_TEST: ( _WORK_JOURNAL_PROTOCOL, ),
}

# The inline context files the verb computes.
SPECIALISTS_FILE = "specialists.json"
TYPE_GUIDELINES_FILE = "type-guidelines.json"
CHECKERS_FILE = "checkers.json"
CHANGE_LIST_FILE = "change-list.json"
KNOWN_DEFECTS_FILE = "known-defects.json"

# The keys of the change list and of the known-defects file.
_SINCE = "since"
_FROM_BUILD = "from_build"
_CHANGED_PATHS = "paths"
_BUGS = "bugs"

# The keys of the bundle, of its payload, of a path entry and of an inline entry's text.
_EXPERT = "expert"
_PAYLOAD = "payload"
_PROTOCOLS = "protocols"
_SOURCE = "source"
_CONTEXT = "context"
_CONTEXT_INLINE = "context_inline"
_TEXT = "text"
_RESULT = "result"
_TARGET_DOC = "target_doc"
_GUIDELINES = "guidelines"
_RULES = "rules"
_DECISIONS = "decisions"
_VERSION = "version"
_VERSION_FILES = "version_files"

# The keys of the verb's answer.
_BUNDLE = "bundle"
_WARNINGS = "warnings"
_ERROR = "error"

# The settings sections and keys the verb reads.
_REVIEW_SECTION = "review"
_CLASSES_KEY = "classes"
_CLASS_KEY = "class"
_EXPERTS_KEY = "experts"
_MAIN_KEY = "main"
_NAME_KEY = "name"
_PATHS_KEY = "paths"
_SCOPE_SEP = "@"

# The keys of the design material answer.
_MISSING_TASKS = "missing_tasks"
_FILES_KEY = "files"
_FOLDERS_KEY = "folders"

# The pieces of a review class glob: the separator, the any-depth segment and the wildcard marks.
_PATH_SEP = "/"
_GLOB_DEEP = "**"
_GLOB_MARKS = ( "*", "?" )
_EXPERT_KEY_SEP = "."

# The suffix of a status note, named after its folder.
_MD_SUFFIX = ".md"

# The heading of a run's entry in a journal.

# The warning of a build whose change list the coordinator computes itself.
WARN_CHANGE_LIST_LEFT = ( "change list not computed: the build starts neither from the last implementation "
                          "build's branch nor from the base branch after that build was accepted; compute it from "
                          "the build it starts from and add it as context_inline change-list.json" )

# The warning prefix of an included asset whose note is gone.
_WARN_MEMBER_NOT_FOUND = "included asset not found: "

# How text is read and how a subprocess's undecodable bytes are read.
_ENCODING = "utf-8"
_DECODE_ERRORS = "replace"

# The bots whose commits only lay a document out anew: its folder and its parts hold the text they found.
_LAYOUT_AUTHORS = ( doc_folder_commit.AUTHOR_EMAIL, doc_split.AUTHOR_EMAIL )

# The seconds the git call may run before it counts as failed.
_GIT_TIMEOUT_S = 60

# The exit codes of the verb: an answer, a refusal.
_EXIT_OK = 0
_EXIT_REFUSED = 1


def _is_glob_match(pattern: str, rel: PurePosixPath) -> bool:
  """
  Tell whether one review class glob covers a path.

  Args:
    pattern: The glob from a class's `paths`.
    rel: The document's path relative to the settings root.

  Returns:
    True when the glob covers the path: right-anchored for a pattern without `**`, over the whole path for a pattern
    with it, where `**` spans any number of segments and `*` and `?` stay inside one.
  """
  # a pattern without `**` matches from the right, a wildcard never crossing a separator
  if _GLOB_DEEP not in pattern:
    return rel.match(pattern)

  # a pattern with `**` matches the whole path: `**` is any run of whole segments, the rest stays in its segment
  parts: list[str] = []
  for segment in pattern.split(_PATH_SEP):
    if segment == _GLOB_DEEP:
      parts.append("(?:[^/]+/)*")
    else:
      parts.append(re.escape(segment).replace(r"\*", "[^/]*").replace(r"\?", "[^/]") + _PATH_SEP)
  return re.fullmatch("".join(parts).rstrip(_PATH_SEP), rel.as_posix()) is not None


def _count_literal_prefix(pattern: str) -> int:
  """
  Count the leading segments of a glob that carry no wildcard.

  Args:
    pattern: The glob from a class's `paths`.

  Returns:
    The number of segments before the first one holding `*` or `?`.
  """
  depth = 0

  # the first wildcard segment ends the literal prefix
  for segment in pattern.split(_PATH_SEP):
    if any(mark in segment for mark in _GLOB_MARKS):
      break
    depth += 1
  return depth


def _read_review(repo: Path) -> dict:
  """
  Read the review section the runtime dispatches from.

  Args:
    repo: The settings root.

  Returns:
    The review section with the local overlay merged on.

  Raises:
    ValueError: If the settings cannot be read.
  """
  return spec_paths.read_merged_sections(repo, _REVIEW_SECTION)[_REVIEW_SECTION]


def _find_review_class(review: dict, kind: str, rel: PurePosixPath) -> dict:
  """
  Find the review class that reviews a document of one kind at one path.

  Args:
    review: The review section of the settings.
    kind: The document's review type, the part of a class label before `@`.
    rel: The document's path relative to the settings root.

  Returns:
    The deepest scoped class of the kind whose paths cover the document, else the first shared class of the kind,
    else an empty object.
  """

  # Domain(spec.dispatch):
  # # The review class of a job's document
  # A job the coordinator dispatches takes its writer and its protocols from the review class that will later review
  # the document the job writes, so the job and the review of its result always agree. Among the classes of the
  # document's kind, a class scoped to a product wins whenever its paths cover the document, and the shared class of
  # the kind is the fallback. Where several scoped classes cover the document, the one anchored deepest before its
  # first wildcard wins, and the order they are configured in settles a tie. A scoped class whose paths do not cover
  # the document is never used. A document in a folder of its own name is covered by every path that would cover it
  # as a lone file.

  # Decision: the routing rule of the review plugin is repeated here, not imported — a plugin never imports another
  # plugin's Python, and the review plugin offers no verb that answers for a document that does not exist yet.

  # a document that is the note of its own folder is covered by a glob that names it as a lone file too
  forms = ( rel, rel.parent.parent / rel.name ) if rel.stem == rel.parent.name else ( rel, )
  fallback: dict = {}
  scoped: list[tuple[int, int, dict]] = []

  # one pass in configuration order: scoped classes that cover the document are ranked, the first shared one kept
  for index, entry in enumerate(review.get(_CLASSES_KEY) or []):
    # guard: an entry that is no object names no class
    if not isinstance(entry, dict):
      continue
    type_part, _sep, scope = str(entry.get(_CLASS_KEY) or "").partition(_SCOPE_SEP)

    # guard: a class of another kind has nothing to say about this document
    if type_part != kind:
      continue
    patterns = [ str(pattern) for pattern in entry.get(_PATHS_KEY) or [] ]
    if scope and any(_is_glob_match(pattern, form) for pattern in patterns for form in forms):
      depth = max(( _count_literal_prefix(pattern) for pattern in patterns ), default = 0)
      scoped.append(( -depth, index, entry ))
    if not scope and not fallback:
      fallback = entry

  # the deepest covering scoped class, else the shared one
  return min(scoped, key = lambda ranked: ranked[:2])[2] if scoped else fallback


def _read_main_writer(review_class: dict) -> str | None:
  """
  Read the first main writer a review class names.

  Args:
    review_class: The review class entry.

  Returns:
    The expert name, or None when the class names no main writer.
  """
  writers = ( review_class.get(_EXPERTS_KEY) or {} ).get(_MAIN_KEY) or []
  expert = writers[0].get(_NAME_KEY) if writers and isinstance(writers[0], dict) else None
  return expert if isinstance(expert, str) and expert else None


class JobInputRefusedError(Exception):
  """
  Refusal to assemble a job's input.

  Raised where the job must not be dispatched: the message names the reason for the operator.
  """


class JobInput:
  """
  Input of one release job the spec coordinator dispatches.

  Answers who runs the job and what it is handed, for a release's `Build`, its `Test`, and a continuation of either.

  Responsibilities:
    - Assemble the bundle of the job from the release note, its included assets and the settings.
    - Refuse where the job must not be dispatched.

  Attributes:
    repo: The settings root every path of the answer is relative to.
    note: The release note.
    label: The job label, `Build` or `Test`.
    continuation: Whether the job continues a run that is already recorded on the note.
    build: The number of the build a new `Build` job opens, or None.
    plan_waived: Whether the owner's coordinator rules waive the code plan.
    is_for_gaps: Whether the continuation carries out the tasks the build's report is silent about.
    warnings: The gaps met while assembling, in the order they were met.
  """

  def __init__(self, repo: Path, note: Path, *, label: str, continuation: bool = False, build: int | None = None,
               plan_waived: bool = False, is_for_gaps: bool = False) -> None:
    """
    Read the release note and what the settings say about the product that owns it.

    Args:
      repo: The settings root of the repository.
      note: The release note.
      label: The job label, `Build` or `Test`.
      continuation: Whether the job continues a run that is already recorded on the note.
      build: The number of the build a new `Build` job opens, or None.
      plan_waived: Whether the owner's coordinator rules waive the code plan.
      is_for_gaps: Whether the continuation carries out the tasks the build's report is silent about.

    Raises:
      JobInputRefusedError: When no product owns the release.
      OSError: When a file cannot be read.
      ValueError: When the settings cannot be read or a file is not UTF-8 text.
    """
    # what the caller asked for
    self.repo: Path = repo
    self.note: Path = note
    self.label: str = label
    self.continuation: bool = continuation
    self.build: int | None = build
    self.plan_waived: bool = plan_waived
    self.is_for_gaps: bool = is_for_gaps

    # the gaps met while assembling
    self.warnings: list[str] = []

    # the release note as it stands, and its folder
    self._text: str = spec_paths.read_text(note)
    self._values: dict = spec_frontmatter.parse(self._text)[0]
    self._folder: Path = note.parent

    # the product that owns the release, with the settings the runtime dispatches from
    self._settings: dict = resolve_product.read_runtime_settings(repo)
    key, record = resolve_product.effective_record_by_path(
        repo, self._rel(note), products = resolve_product.read_runtime_products(repo))

    # guard: a release no product owns has no implementer, no specialists and no guidelines
    if key is None or record is None:
      raise JobInputRefusedError(f"no product owns {self._rel(note)}")
    self._key: str = key
    self._record: dict = record

    # the included assets that are still part of the release
    self._members: list[Path] = self._find_all_members()

  def _rel(self, path: Path) -> str:
    # every path of the answer is named relative to the settings root
    return path.resolve().relative_to(self.repo.resolve()).as_posix()

  def _find_all_members(self) -> list[Path]:
    # a member whose note is gone is reported; a cancelled one is built into nothing and tested as nothing
    members: list[Path] = []
    for note in release_delta.resolve_included_notes(self.repo, self._text):
      if not note.is_file():
        self.warnings.append(f"{_WARN_MEMBER_NOT_FOUND}{note.name}")
      elif not flip_gate.is_true(spec_frontmatter.parse(spec_paths.read_text(note))[0], Gate.SPEC_CANCELLED):
        members.append(note)
    return members

  def _find_all_start_docs(self) -> list[Path]:
    # each member's start document, named by the type its own product declares; one not written yet is left out
    starts: list[Path] = []
    for note in self._members:
      record = resolve_product.effective_record_by_path(self.repo, self._rel(note))[1] or {}
      name = asset_types.start_doc(asset_types.type_of(note), record)[0]
      if name and ( start := doc_paths.locate(note.parent, name) ).is_file():
        starts.append(start)
    return starts

  def _read_stage(self, doc: Path) -> str | None:
    # a document that does not exist has no stage
    if not doc.is_file():
      return None
    return spec_frontmatter.parse(spec_paths.read_text(doc))[0].get(StageKey.STAGE, "")

  def _find_expert(self) -> str:
    # a build goes to the release implementer of the owning product
    if self.label == LABEL_BUILD:
      expert = resolve_product.find_release_implementer(self.repo, self._key, settings = self._settings)

      # guard: without an implementer nobody can run the build
      if not expert:
        raise JobInputRefusedError(f"product {self._key} has no release implementer")
      return expert

    # a test run goes to the main writer of the result document's review class
    expert = _read_main_writer(self._find_class())

    # guard: a class without a main writer names nobody to run the tests
    if expert is None:
      raise JobInputRefusedError(f"review class {_RESULT_CLASSES[self.label]} names no main writer")
    return expert

  def _find_class(self) -> dict:
    # the class that will review the job's result document, which need not exist yet: a first run has no report
    rel = PurePosixPath(self._rel(doc_paths.locate(self._folder, _RESULT_DOCS[self.label])))
    return _find_review_class(_read_review(self.repo), _RESULT_CLASSES[self.label], rel)

  def _review(self) -> dict:
    # the review section as the runtime sees it, the local overlay merged on
    return _read_review(self.repo)

  def _build_protocols(self) -> list[str | dict[str, str | bool]]:
    # the section default, then the class's own list, each named once and the job's own protocol left out of them
    own = _OWN_PROTOCOLS[self.label]
    configured = [ *( self._review().get(_PROTOCOLS) or [] ), *( self._find_class().get(_PROTOCOLS) or [] ) ]
    named = [ ref for ref in dict.fromkeys(configured) if ref != own ]

    # then the job's own protocol as text of the first message, then the references the job names itself
    extra = [ ref for ref in _NAMED_PROTOCOLS[self.label] if ref not in named ]
    return [ *named, *gate_dispatch.build_embedded_protocols([ own ]), *extra ]

  def _find_all_source(self) -> list[Path]:
    # a test run reads the release's test plan, or the members' start documents and test cases without one
    if self.label == LABEL_TEST:
      return self._find_all_test_source()
    plan = doc_paths.locate(self._folder, SiblingDoc.CODE_PLAN)
    stage = self._read_stage(plan)

    # an approved plan is the whole source
    if stage == Stage.APPROVED:
      return [ plan ]

    # guard: a plan that is neither approved nor waived is not settled, so nothing is built from it
    if stage != Stage.CANCELLED and not ( stage is None and self.plan_waived ):
      raise JobInputRefusedError(f"{self._rel(plan)} is neither approved nor waived")
    return self._find_all_start_docs()

  def _find_all_test_source(self) -> list[Path]:
    plan = doc_paths.locate(self._folder, SiblingDoc.TEST_PLAN)
    stage = self._read_stage(plan)

    # without a plan, or with a cancelled one, the tester reads the members' start documents and their test cases
    if stage is None or stage == Stage.CANCELLED:
      cases = [ doc_paths.locate(note.parent, SiblingDoc.TEST_PLAN) for note in self._members ]
      return [ *self._find_all_start_docs(), *( case for case in cases if case.is_file() ) ]

    # guard: a plan that exists and is not approved yet holds the test run
    if stage != Stage.APPROVED:
      raise JobInputRefusedError(f"{self._rel(plan)} is not approved")
    return [ plan ]

  def _find_all_context(self) -> list[Path]:
    # the design material every release role is handed: the top-level files of the release's product and of each
    # product down to an included asset's own, then the folder of every included asset
    material = resolve_product.build_design_material(self.repo, self._rel(self.note))
    return [ self.repo / path for path in ( *material[_FILES_KEY], *material[_FOLDERS_KEY] ) ]

  def _find_all_journals(self) -> list[Path]:
    # the job's own journal, and for a build the tester's report after a red accepted run
    journal = doc_paths.locate(self._folder, _RESULT_DOCS[self.label])
    red_run = doc_paths.locate(self._folder, SiblingDoc.TEST_REPORT)
    is_red = self.label == LABEL_BUILD and self._has_red_accepted_run(red_run)
    return [ *( [ journal ] if journal.is_file() else [] ), *( [ red_run ] if is_red else [] ) ]

  def _build_journal_entries(self, journals: list[str]) -> list[dict[str, str | bool]]:
    """
    Wrap the report journals into bundle entries.

    Args:
      journals: The repo-relative notes of the journals.

    Returns:
      The entries: each journal's note and its newest build as text, its earlier builds by path, newest first.

    Raises:
      OSError: When a file cannot be read.
      ValueError: When a file is not UTF-8 text.
    """

    # Domain(spec.dispatch):
    # # A job reads the latest report, and the earlier ones only when it needs them
    # A build or a test run is handed the release's reports with the entry of the newest build as text. The entries
    # of earlier builds are named by path, newest first, because the newest entry repeats everything that is still
    # open.

    # each journal's note and its newest build as text, its older builds by name
    entries: list[dict[str, str | bool]] = []
    for journal in journals:
      note = self.repo / journal
      builds = [ self._rel(path) for _build, path in report_builds.list_builds(note) if path != note ]
      entries += gate_dispatch.build_embedded_entries([ journal, *builds[:1] ])
      entries.extend({ **entry } for entry in gate_dispatch.build_path_entries(builds[1:]))
    return entries

  def _find_gaps(self) -> list[dict[str, str]]:
    """
    Find the tasks the report of the current build is silent about.

    Returns:
      The missed tasks in the plan's order.

    Raises:
      JobInputRefusedError: When no task is missing.
      OSError: When a file cannot be read.
      ValueError: When a file is not UTF-8 text.
    """
    # the tasks the build's report is silent about, for the one continuation that carries them out
    answer = build_gaps.find_gaps(self.repo, self.note)
    if not answer[build_gaps.MISSING]:
      raise JobInputRefusedError("the report of the build names every task of the plan")
    return answer[build_gaps.MISSING]

  def _read_number(self, key: str) -> int:
    # a build key that is absent or not a number counts as no build
    raw = str(self._values.get(key, "")).strip()
    return int(raw) if raw.isascii() and raw.isdecimal() else 0

  def _has_red_accepted_run(self, report: Path) -> bool:
    """
    Tell whether a red test run the operator accepted stands behind the build.

    Args:
      report: The tester's report.

    Returns:
      True when the report records such a run of the build this one follows.

    Raises:
      OSError: When a file cannot be read.
      ValueError: When a file is not UTF-8 text.
    """

    # Domain(spec.dispatch):
    # # A build after a red accepted test run
    # A build that follows a red test run the operator accepted starts from that run's failures, so it is handed the
    # tester's report. The run is red and accepted when its report was accepted by review, review of it is over, and
    # the release still does not count as passing its tests. The run belongs to this build when it is the latest run
    # of the report and it tested the build that stood right before this one: the current build for a build that is
    # about to start, the build before the current one for a continuation.

    # guard: without a report there was no run
    if not report.is_file():
      return False
    text = spec_paths.read_text(report)
    values = spec_frontmatter.parse(text)[0]

    # guard: a report not accepted, or still under review, records no accepted run
    if ( values.get(SpecKey.REVIEW_RESULT, "") not in ReviewResultValue.ACCEPTED
         or flip_gate.is_true(values, SpecKey.REVIEW_ACTIVE) ):
      return False

    # guard: a release that passes its tests has no red run to fix
    if flip_gate.is_true(self._values, Gate.TESTS_PASSING):
      return False

    # the latest run of the report, its first entry, must have tested the build this one follows
    entries = report_builds.list_builds(report)
    key = ReleaseKey.IMPL_BUILD if self.continuation else ReleaseKey.BUILD
    tested = self._read_number(key) - ( 1 if self.continuation else 0 )
    return bool(entries) and entries[0][0] == tested

  def _build_change_list(self, record: dict | None) -> dict | None:
    """
    Build the list of catalog documents that changed since the previous build.

    Args:
      record: The registry record of the build, or None.

    Returns:
      The moment the list runs from, the previous build's number and the changed paths; None when the job gets no
      list.

    Raises:
      JobInputRefusedError: When git cannot tell what changed.
      OSError: When a file cannot be read.
    """

    # Domain(spec.dispatch):
    # # The change list of a build
    # A build after the first redoes only what changed since the build it starts from, so it is handed the list of
    # catalog documents that changed since the previous build was dispatched. That moment applies in two cases: the
    # build starts from the previous build's branch, whatever that build ended with, or it starts from the base
    # branch after the previous build was accepted. From any other start point the moment is not on record, so the
    # list is not computed here: the coordinator works it out and adds it to the job's input. A continuation and a
    # first build get no list, because a continuation is no new build and its task is the remarks on the report, and
    # a first build has nothing to redo selectively. A document divided into parts counts with all its parts. A
    # commit that only lays a document out anew, moving it into its folder or dividing it into parts, changes no
    # document and puts nothing on the list.

    previous = self._read_number(ReleaseKey.IMPL_BUILD)
    since = str(self._values.get(ReleaseKey.IMPL_BUILD_AT, "")).strip()

    # guard: a first build, a continuation and a build whose start moment is unknown get no list
    if self.continuation or record is None or not previous or not since:
      return None

    # where the build starts, set against the previous build's branch and outcome
    branch_from = record.get(BuildRegistryKey.BRANCH_FROM)
    prior = self._read_previous(previous)
    from_previous = prior is not None and branch_from == prior.get(BuildRegistryKey.BRANCH)
    accepted = prior is not None and prior.get(BuildRegistryKey.OUTCOME) == BuildOutcomeKind.ACCEPTED

    # guard: the list runs since the previous build when the build starts from that build's branch, or from the base
    # branch after that build was accepted; from any other point the coordinator computes the list itself, and the
    # warning tells it so
    if not (from_previous if branch_from is not None else accepted):
      self.warnings.append(WARN_CHANGE_LIST_LEFT)
      return None

    # the catalog documents the build reads, as git saw them change since that moment
    sources = [ part for path in self._find_all_source() for part in ( path, *doc_parts.list_parts(path) ) ]
    paths = [ self._rel(path) for path in ( *sources, *self._find_all_context() )
              if path.name not in ( SiblingDoc.CODE_REPORT, SiblingDoc.TEST_REPORT ) ]
    return { _SINCE: since, _FROM_BUILD: previous, _CHANGED_PATHS: self._read_all_changed(since, paths) }

  def _read_previous(self, build: int) -> dict | None:
    # the registry record of the previous build; a build the registry does not hold has none
    try:
      return build_registry.BuildRegistry.for_path(self.repo, str(self.note)).read_record(build)
    except build_registry.BuildRegistryRefusedError:
      return None

  def _read_all_changed(self, since: str, paths: list[str]) -> list[str]:
    """
    List the files among the given ones that a commit changed since a moment.

    A commit that only lays a document out anew does not count.

    Args:
      since: The moment, as git reads it.
      paths: The repo-relative files.

    Returns:
      The changed paths, sorted and without repeats.

    Raises:
      JobInputRefusedError: When git cannot be run, times out or fails.
    """
    # guard: with nothing to look at, nothing changed
    if not paths:
      return []

    # a git call that cannot run or fails leaves the list unknown, so the job is not dispatched
    try:
      res = subprocess.run(
          [
              "git", "log", f"--since={since}", "--relative", "-z", "--name-only", "--format=%x01%ae%x02", "--",
              *paths,
          ],
          cwd = str(self.repo), capture_output = True, text = True, check = False, encoding = _ENCODING,
          errors = _DECODE_ERRORS, timeout = _GIT_TIMEOUT_S,
      )
    except ( OSError, ValueError, subprocess.TimeoutExpired ) as error:
      raise JobInputRefusedError(f"change list could not be read: {error}") from error

    # guard: a failed git call is a refusal, never an empty list
    if res.returncode != 0:
      raise JobInputRefusedError(f"change list could not be read: {res.stderr.strip()[:240]}")

    # each commit is its author's address and the names of its files; git puts a line break before the first name
    changed: set[str] = set()
    for record in res.stdout.split("\x01")[1:]:
      email, _mark, names = record.partition("\x02")
      if email not in _LAYOUT_AUTHORS:
        changed.update(name for entry in names.split("\0") if ( name := entry.lstrip("\n") ))
    return sorted(changed)

  def _read_record(self) -> dict | None:
    # a test run has no branch
    if self.label != LABEL_BUILD:
      return None

    # a continuation runs on the current build's branch; a new build on the branch its `open` recorded
    try:
      registry = build_registry.BuildRegistry.for_path(self.repo, str(self.note))
      return registry.read_current() if self.continuation else registry.read_record(self._require_build())
    except build_registry.BuildRegistryRefusedError as error:
      raise JobInputRefusedError(str(error)) from error

  def _require_build(self) -> int:
    # guard: a new build is named by the number its registry record was opened under
    if self.build is None:
      raise JobInputRefusedError("a Build that is no continuation needs --build")
    return self.build

  def _build_inline(self, record: dict | None) -> dict[str, str | dict[str, str | bool]]:
    inline: dict[str, str | dict[str, str | bool]] = {}

    # a test run is told which bugs the release left for later, so a test failing only on one of them is marked, not
    # proposed
    if self.label == LABEL_TEST:
      inline[KNOWN_DEFECTS_FILE] = self._embed_json({ _BUGS: self._find_all_deferred_bugs() })
      return inline

    # a build is handed the product's specialists, the guidelines of each member's type and the project's checkers
    try:
      specialists = resolve_product.build_specialists(self.repo, self._key, settings = self._settings)
      type_guidelines = release_delta.read_type_guidelines(self.repo, self.note)
      checkers = resolve_product.build_checkers(self.repo)
    except ValueError as error:
      raise JobInputRefusedError(str(error)) from error
    self.warnings.extend(type_guidelines.get(_WARNINGS) or [])
    inline[SPECIALISTS_FILE] = self._embed_json(specialists)
    inline[TYPE_GUIDELINES_FILE] = self._embed_json(type_guidelines)
    inline[CHECKERS_FILE] = self._embed_json(checkers)

    # and, after the first build, the list of what changed since the build it starts from
    changes = self._build_change_list(record)
    if changes is not None:
      inline[CHANGE_LIST_FILE] = self._embed_json(changes)
    return inline

  def _find_all_deferred_bugs(self) -> list[dict]:
    """
    Find the catalog bugs the release left for a later release.

    Returns:
      The bug records the release lists as deferred and that exist in the catalog, in the release's own order and
      without repeats.

    Raises:
      JobInputRefusedError: If the catalog settings cannot be read.
    """

    # the catalog's bugs by link; a settings error refuses the job
    try:
      bugs = { bug[bug_candidates.LINK]: bug for bug in bug_candidates.find_all_bugs(self.repo) }
    except ValueError as error:
      raise JobInputRefusedError(str(error)) from error

    # each deferred link that names an existing bug, in the release's own order
    deferred = spec_frontmatter.read_list(self._text, ReleaseKey.DEFERRED)
    return [ bugs[link] for link in dict.fromkeys(link.strip() for link in deferred) if link in bugs ]

  @staticmethod
  def _embed_json(value: dict) -> dict[str, str | bool]:
    # a computed file travels as text of the first message, so the job never opens it
    return { _TEXT: json.dumps(value, ensure_ascii = False), gate_dispatch.WireKey.EMBED: True }

  def _build_payload(self, expert: str, record: dict | None) -> dict:
    """
    Build the payload of the job.

    Args:
      expert: The expert key the job goes to.
      record: The build registry record the job runs under, or None for a test run.

    Returns:
      The payload; a build's also names its branch, its version and the version files, and the branch it starts from
      unless it is a continuation.

    Raises:
      JobInputRefusedError: If a build's version cannot be formed or its version files cannot be named.
    """
    # the guidelines of the expert's role and the operator's rules for this kind of job
    role = expert.partition(_EXPERT_KEY_SEP)[2] or expert
    guidelines, guideline_warnings = gate_dispatch.collect_guideline_paths(
        self.repo, self._record, role, asset_type = asset_types.type_of(self.note),
    )
    rules, rule_warnings = job_rules.read_rule_paths(self.repo, self._rel(self.note), _RULE_KINDS[self.label])
    self.warnings += [ *guideline_warnings, *rule_warnings ]

    # the destination, then the material named beside the two buckets
    payload: dict = {
        _TARGET_DOC: self._rel(doc_paths.locate(self._folder, _RESULT_DOCS[self.label])),
        _GUIDELINES: guidelines,
        _RULES: rules,
        _DECISIONS: gate_dispatch.collect_decisions_paths(self.repo, self._folder, self._record),
    }

    # a build runs on the branch its registry record names; a continuation ignores where the build started from
    if record is not None:
      payload[BuildRegistryKey.BRANCH] = record.get(BuildRegistryKey.BRANCH)
      if not self.continuation:
        payload[BuildRegistryKey.BRANCH_FROM] = record.get(BuildRegistryKey.BRANCH_FROM)
      payload.update(self._build_version(int(record[BuildRegistryKey.BUILD])))
    return payload

  def _build_version(self, build: int) -> dict[str, str | list[str]]:
    """
    Name the version a build carries and the files that state it.

    A continuation gets the version the release note already carries, and the version of its own build when the note
    carries none. Nothing is written.

    Args:
      build: The number of the build the job runs under.

    Returns:
      `version`, and `version_files` as paths relative to the top of the checkout.

    Raises:
      JobInputRefusedError: If the version cannot be formed or would be below the product's previous one, or the
        version settings are refused.
    """

    # Domain(spec.dispatch):
    # # A build is told its version
    # A build is handed the version it carries and the files that state it, so it chooses neither. In a product
    # numbered by release and build, a new build gets the version of its own number. A version the operator set as a
    # whole, and the version of a product judged by content, stand for every build. A continuation gets the version
    # the release already carries, because it is no new build, and the version of its own build when the release
    # carries none. Where a version has to be formed and cannot be, or would fall below the product's previous one,
    # the build is stopped before it starts.

    # a version that cannot be formed refuses the job, naming the reason for the operator
    try:
      version = release_version.read_current(self._values) if self.continuation else ""
      if not version:
        version = release_version.read_build_version(self.repo, self._record, self.note, build)
      paths = version_files.read_paths(self._record)
    except (ValueError, OSError) as error:
      raise JobInputRefusedError(str(error)) from error

    # the job writes the files in its own worktree, so they are named from the top of the checkout
    prefix = self.repo.resolve().relative_to(spec_locator.query_repo_root(self.repo).resolve())
    return { _VERSION: version, _VERSION_FILES: [ ( prefix / path ).as_posix() for path in paths ] }

  def build_bundle(self, *, source: list[str] | None = None, context: list[str] | None = None) -> dict:
    """
    Assemble the bundle of the job.

    Guarantees:
      - Every path the job's text obliges is present; the paths the caller adds follow them and replace none.
      - A path is listed once in its bucket, at its first position.
      - The answer is a `dispatch-job` bundle without `job_id` and `dedup_key`, which the caller adds.
      - The job never inherits the dispatching coordinator's protocols; its own protocol, the source the verb
        assembles and the job's report journal with the entry of its newest build (for a build, the tester's red
        report too) reach the job as text of its first message, while the other protocols, the entries of earlier
        builds, the paths the caller adds and the design material are named.
      - The note of a document split into parts travels as text and its parts by name, except the parts of the plan
        that hold missed tasks, which travel as text to the continuation that carries them out.

    Args:
      source: Paths the caller adds to `source`, relative to the settings root.
      context: Paths the caller adds to `context`, relative to the settings root.

    Returns:
      The bundle: `expert`, `payload`, `protocols`, `inherit_protocols` (always false), `source`, `context`,
      `context_inline` and `result`. The computed inline files travel as text of the first message as well.

    Raises:
      JobInputRefusedError: Where the job must not be dispatched: no expert, a plan that is not settled, a build
        registry that refuses, specialists, type guidelines or checkers that cannot be computed, a change list
        that cannot be read, a build's version that cannot be formed, or a continuation for missed tasks when the
        report names every task.
      ValueError: If the settings cannot be read.
    """

    # Contract:
    # Every path the job's text obliges is present in its bucket. The caller's extra paths follow the assembled ones
    # and never replace or remove one, and a path is listed once, at its first position.

    # who runs the job, and for a build the registry record it runs under
    expert = self._find_expert()
    record = self._read_record()

    # Domain(spec.dispatch):
    # # A continuation for missed tasks reads their part of the plan
    # A build that is continued because its report is silent about some tasks is told which tasks those are. Beside
    # the note of the plan, it is handed as text the parts of the plan that hold them. The other parts are named by
    # path. Such a continuation is refused when no task is missing.

    # the one continuation a silent report causes is told the missed tasks
    missing = self._find_gaps() if self.is_for_gaps else []

    # the assembled source travels as text of the first message, the caller's own source after it by name
    assembled = list(dict.fromkeys(self._rel(path) for path in self._find_all_source()))
    added = [ path for path in dict.fromkeys(source or []) if path not in assembled ]

    # the design material and the caller's context travel by name, the journals as text the job returns whole
    material = list(dict.fromkeys(self._rel(path) for path in self._find_all_context()))
    journals = [ path for path in dict.fromkeys(self._rel(path) for path in self._find_all_journals())
                 if path not in material ]
    extra = [ path for path in dict.fromkeys(context or []) if path not in ( *material, *journals ) ]
    named = gate_dispatch.build_document_entries(self.repo, material)
    contexts = _merge_entries(named, self._build_journal_entries(journals),
                              gate_dispatch.build_document_entries(self.repo, extra))

    # the parts of the plan that hold the missed tasks travel as text too
    sources = gate_dispatch.build_document_entries(self.repo, assembled, is_text = True)
    owed = { task[build_gaps.FILE] for task in missing }
    for entry in sources:
      if entry[gate_dispatch.WireKey.PATH] in owed:
        entry[gate_dispatch.WireKey.EMBED] = True
    payload = self._build_payload(expert, record)
    if missing:
      payload[_MISSING_TASKS] = missing

    # the job's own list of protocols is complete, so it does not inherit the coordinator's
    return {
        _EXPERT: expert,
        _PAYLOAD: payload,
        _PROTOCOLS: self._build_protocols(),
        gate_dispatch.WireKey.INHERIT_PROTOCOLS: False,
        _SOURCE: _merge_entries(sources, gate_dispatch.build_document_entries(self.repo, added)),
        _CONTEXT: contexts,
        _CONTEXT_INLINE: self._build_inline(record),
        _RESULT: gate_dispatch.build_result_entries([ _RESULT_DOCS[self.label] ]),
    }


class CascadeJobInput:
  """
  Input of one cascade job of a change into one of its targets.

  Answers who runs the job and what it is handed, for a fold of the change into a target's design, the change
  writer's check of its own design against the target's, and a fold into a target's test plan.

  Responsibilities:
    - Assemble the bundle of the job from the change note, its target and the settings.
    - Refuse where the job must not be dispatched.

  Attributes:
    repo: The settings root every path of the answer is relative to.
    note: The change's status note.
    label: The job label, one of the cascade labels.
    target: The `spec_targets` entry the job concerns.
    warnings: The gaps met while assembling, in the order they were met.
  """

  def __init__(self, repo: Path, note: Path, *, label: str, target: str) -> None:
    # what the caller asked for
    self.repo: Path = repo
    self.note: Path = note
    self.label: str = label
    self.target: str = target

    # the gaps met while assembling
    self.warnings: list[str] = []

    # the change's folder and the product that owns it
    self._folder: Path = note.parent
    record = resolve_product.effective_record_by_path(repo, self._rel(note))[1]

    # guard: a change no product owns has no review classes, guidelines or product files to hand over
    if record is None:
      raise JobInputRefusedError(f"no product owns {self._rel(note)}")
    self._record: dict = record

    # guard: a job concerns only a target the change declares
    declared = spec_frontmatter.read_list(spec_paths.read_text(note), SpecTargetsKey.TARGETS)
    if target not in ( token.strip() for token in declared ):
      raise JobInputRefusedError(f"{target} is not in the spec_targets of {self._rel(note)}")
    target_dir = resolve_product.resolve_asset_token(self._folder, target)

    # guard: a token that names no asset has no folder to fold into
    if target_dir is None:
      raise JobInputRefusedError(f"target {target} names no asset")
    self._target_dir: Path = target_dir

    # guard: every cascade job reads the change's own design, so without it nothing is dispatched
    self._source: Path = doc_paths.locate(self._folder, SiblingDoc.DESIGN)
    if not self._source.is_file():
      raise JobInputRefusedError(f"{self._rel(self._source)} does not exist")

    # guard: a fold returns the target document whole, so a document that does not exist cannot be folded into
    self._written: Path = {
        CascadeLabel.DESIGN: doc_paths.locate(target_dir, SiblingDoc.DESIGN),
        CascadeLabel.CHECK: self._source,
        CascadeLabel.TEST_PLAN: doc_paths.locate(target_dir, SiblingDoc.TEST_PLAN),
    }[label]
    if not self._written.is_file():
      raise JobInputRefusedError(f"{self._rel(self._written)} does not exist")

  def _rel(self, path: Path) -> str:
    # every path of the answer is named relative to the settings root
    return path.resolve().relative_to(self.repo.resolve()).as_posix()

  def _find_all_context(self) -> list[str]:

    # Domain(spec.dispatch):
    # # The input of a change's cascade job
    # Every job that carries a change into one of its targets reads the change's own design as its source, and is
    # handed the whole change folder, the whole target folder and the own files of each product from the change's own
    # down to the target's, everything in its documents' folders included. A folder travels whole, so the change's
    # interface design and its mockups reach the job with everything else. A fold into the target's design or test
    # plan reads the change folder first; the change writer's check of its own design against the target's approved
    # one reads the target folder first.

    change, target = self._rel(self._folder), self._rel(self._target_dir)
    folders = [ target, change ] if self.label == CascadeLabel.CHECK else [ change, target ]

    # the folders, then the product files from the change's product down to the target's
    files = resolve_product.list_lineage_files(self.repo, self._rel(self.note), [ self._rel(self._target_dir) ])
    return list(dict.fromkeys([ *folders, *files ]))

  def _find_all_decisions(self) -> list[str]:
    # the change's registry, then the target's, then the owning product's, each only when it exists
    return list(dict.fromkeys([
        *gate_dispatch.collect_decisions_paths(self.repo, self._folder, {}),
        *gate_dispatch.collect_decisions_paths(self.repo, self._target_dir, {}),
        *gate_dispatch.collect_decisions_paths(self.repo, None, self._record),
    ]))

  def build_bundle(self, *, source: list[str] | None = None, context: list[str] | None = None) -> dict:
    """
    Assemble the bundle of the job.

    Guarantees:
      - Every path the job's rule obliges is present; the paths the caller adds follow them and replace none.
      - A path is listed once in its bucket, at its first position.
      - The answer is a `dispatch-job` bundle without `job_id` and `dedup_key`, which the caller adds.
      - Every path reaches the job by name; only the note of a document split into parts travels as text.

    Args:
      source: Paths the caller adds to `source`, relative to the settings root.
      context: Paths the caller adds to `context`, relative to the settings root.

    Returns:
      The bundle: `expert`, `payload`, `protocols`, `inherit_protocols` (always false), `source`, `context`,
      `context_inline` (always empty) and `result`.

    Raises:
      JobInputRefusedError: When the review class of the document the job writes names no main writer.
      ValueError: If the settings cannot be read.
    """

    # Contract:
    # Every path the job's rule obliges is present in its bucket. The caller's extra paths follow the assembled ones
    # and never replace or remove one, and a path is listed once, at its first position.

    # the writer and the protocols come from the review class of the document the job writes
    written = self._rel(self._written)
    kind = str(spec_frontmatter.parse(spec_paths.read_text(self._written))[0].get(_DOC_TYPE_KEY) or "").strip()
    review = _read_review(self.repo)
    review_class = _find_review_class(review, kind, PurePosixPath(written))
    expert = _read_main_writer(review_class)

    # guard: a class without a main writer names nobody to run the job
    if expert is None:
      raise JobInputRefusedError(f"review class of {written} names no main writer")
    protocols = list(dict.fromkeys([ *( review.get(_PROTOCOLS) or [] ), *( review_class.get(_PROTOCOLS) or [] ) ]))

    # the guidelines of the expert's role, read for the product and the asset that own the written document
    owner_record = resolve_product.effective_record_by_path(self.repo, written)[1] or {}
    asset_dir = doc_paths.home(self._written)
    asset_note = asset_dir / f"{asset_dir.name}{_MD_SUFFIX}"
    guidelines, guideline_warnings = gate_dispatch.collect_guideline_paths(
        self.repo, owner_record, expert.partition(_EXPERT_KEY_SEP)[2] or expert,
        asset_type = asset_types.type_of(asset_note),
    )
    self.warnings += guideline_warnings

    # the change's design, the folders and the product files, then the caller's own paths
    assembled = [ self._rel(self._source) ]
    material = self._find_all_context()
    added = [ path for path in dict.fromkeys(source or []) if path not in assembled ]
    extra = [ path for path in dict.fromkeys(context or []) if path not in material ]
    return {
        _EXPERT: expert,
        _PAYLOAD: { _TARGET_DOC: written, _GUIDELINES: guidelines, _DECISIONS: self._find_all_decisions() },
        _PROTOCOLS: protocols,
        gate_dispatch.WireKey.INHERIT_PROTOCOLS: False,
        _SOURCE: gate_dispatch.build_document_entries(self.repo, [ *assembled, *added ]),
        _CONTEXT: gate_dispatch.build_document_entries(self.repo, [ *material, *extra ]),
        _CONTEXT_INLINE: {},
        _RESULT: gate_dispatch.build_result_entries([ self._written.name ]),
    }


def _merge_entries(*groups: Iterable[dict]) -> list[dict]:
  """
  Join groups of bucket entries into one bucket.

  Args:
    groups: The groups of entries in the order they travel.

  Returns:
    The entries of every group, each path once, as its first entry stands.
  """
  merged: dict[str, dict] = {}
  for group in groups:
    for entry in group:
      merged.setdefault(entry[gate_dispatch.WireKey.PATH], entry)
  return list(merged.values())


def _print_refusal(error: str) -> int:
  # the refusal carries no bundle at all, never a partial one
  print(json.dumps({ _BUNDLE: None, _WARNINGS: [], _ERROR: error }, ensure_ascii = False))
  return _EXIT_REFUSED


def main(argv: list[str]) -> int:
  """
  Print the input of a release job or of a change's cascade job as one JSON line.

  Works in the settings root of the checkout the command runs in.

  Guarantees:
    - For a command line that parses, standard output holds exactly one JSON line.
    - A successful answer exits 0 and carries the bundle and the warnings.
    - A refusal exits 1 and carries no bundle, no warnings and the reason; it is given wherever the job must not be
      dispatched.

  Args:
    argv: Command-line arguments, excluding the program name: the release or change note, relative to the
      settings root; `--label` with `Build`, `Test` or a cascade label; `--target TOKEN`, the `spec_targets` entry
      a cascade job concerns, required for a cascade label and refused for a release one; `--continuation` for a
      continuation of the run on record; `--gaps` for the continuation that carries out the tasks the build's
      report is silent about; `--build N` for the build a new `Build` opens; `--plan-waived` when the
      owner's coordinator rules waive the code plan; `--source PATH` and `--context PATH`, each repeatable, for
      paths the caller adds.

  Returns:
    Exit code: 0 for an answer, 1 for a refusal.

  Raises:
    SystemExit: With code 2 when `--label` is missing or unknown, or `argv` holds an unknown argument; nothing is
      printed to standard output.
  """

  # Contract:
  # For a command line that parses, stdout carries exactly one JSON line. Exit 0 answers `{"bundle", "warnings"}`;
  # exit 1 answers `{"bundle": null, "warnings": [], "error"}` wherever the job must not be dispatched, never a
  # partial bundle. A usage error exits 2 through argparse with nothing on stdout. The coordinator agent passes the
  # bundle to `dispatch-job` and reports each warning.

  # the note, the job and the caller's own additions from the command line
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs job-input")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--label", required = True, choices = ( LABEL_BUILD, LABEL_TEST, *_CASCADE_LABELS ))
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--target", default = None)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--continuation", action = "store_true")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--gaps", action = "store_true")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--build", type = int, default = None)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--plan-waived", action = "store_true")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--source", action = "append", default = [])
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--context", action = "append", default = [])
  args = parser.parse_args(argv)

  # the directory whose settings the answer reads, and the note named relative to it
  repo = spec_locator.query_settings_root()
  note = repo / args.note

  # guard: a note that is no file names no release
  if not note.is_file():
    return _print_refusal(f"note not found: {note}")

  # guard: a note outside the repository belongs to no product of it
  try:
    note.resolve().relative_to(repo.resolve())
  except ValueError:
    return _print_refusal(f"note outside the repository: {note}")

  # guard: a cascade job concerns one target, and a release job none
  is_cascade = args.label in _CASCADE_LABELS
  if is_cascade != ( args.target is not None ):
    return _print_refusal(f"{args.label} needs --target" if is_cascade else f"{args.label} takes no --target")

  # every refusal, and settings that cannot be read, answer with the reason and no bundle
  try:
    job: JobInput | CascadeJobInput = (
        CascadeJobInput(repo, note, label = args.label, target = args.target) if is_cascade
        else JobInput(repo, note, label = args.label, continuation = args.continuation, build = args.build,
                      plan_waived = args.plan_waived, is_for_gaps = args.gaps) )
    bundle = job.build_bundle(source = args.source, context = args.context)
  # waiver: `VaultRootError` derives from `BaseException`; it is caught here so that a content root the settings
  # reject is a refusal with its reason, as every other unreadable setting is
  except ( JobInputRefusedError, ValueError, spec_paths.VaultRootError ) as error:
    return _print_refusal(str(error))

  # the answer, one JSON line
  print(json.dumps({ _BUNDLE: bundle, _WARNINGS: list(dict.fromkeys(job.warnings)) }, ensure_ascii = False))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
