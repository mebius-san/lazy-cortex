"""
`/lazy-review.finalize <file>` — close out a fully-approved doc.

The finalizing commit:

1. Folds all edit-annotation markers into the final text (via
   :func:`body.fold_edit_markers` in the configured style, foreign protected sections kept intact).
2. Drops the top banner block (whichever state it was in).
3. Drops the approve-checkbox line.
4. Drops every other system callout (`#review/<x>`) from the body
   but keeps `# History`, which takes over the marked lines of the removed
   `# Review log`; for a report class it also drops the report's discussion block.
5. Strips every transient `review_*` frontmatter key by prefix (everything except `review_result`).
6. Stamps the terminal `review_result` outcome
   (`approved` | `approved-with-concerns`) when `review_approved` is affirmative — the discriminator
   downstream apply-gate md-scan routines key off. A `review_approved` that is present but not affirmative
   drops any stale `review_result` and any stale `approved` / `approved-with-concerns` status callout
   (status callouts of other states stay) and stamps nothing. The open
   transition unsets it on every fresh review.
7. Single atomic commit carrying `Doc-Review-Phase: finalize`
   trailer under the bot identity.

Idempotent: re-running finalize on an already-finalized document
(no transient `review_*` keys, so no `review_approved`; `review_result` already stamped,
status callout already in place) produces byte-identical output →
no-op. An existing `review_result` and approved status callout are kept only while `review_approved` is absent;
when it is present but not affirmative, both are dropped.
"""
from __future__ import annotations

import argparse
import contextlib
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import body as _body  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import edit_markup as _edit_markup  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_class as _doc_class  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import size_gate as _size_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # noqa: E402  # pylint: disable=import-error,wrong-import-position,deprecated-module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_journal as _journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import BotIdentity, Bucket, JobKey, Paths, ResultValue, ReviewKey, Style  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold  # noqa: E402


# `concerns-decision` is the retired pause banner: never a state, only stripped as a legacy leftover
_BANNER_RE = re.compile(
    r"(?ms)^>\s*\[!\w+\][^\n]*"
    r"#review/(?:in-process|action-needed|ready|finalizing|concerns-decision)"
    r"[^\n]*\n(?:>[^\n]*\n)*(?:\n)*"
)
_SYSTEM_CALLOUT_RE = re.compile(
    r"(?ms)^>\s*\[!\w+\][^\n]*#review/[a-z-]+[^\n]*\n(?:>[^\n]*\n)*\n?"
)
# Operator-facing blocks finalize must never carry into an approved document. A decision-
# candidate has no `#review/` tag, so the system-callout strip never sees it; ticked or not, it
# is a questionnaire the writer was obliged to fold. A command callout whose body is non-empty
# holds an operator instruction still in flight.
_LEFTOVER_CALLOUT_RES = (
    ("decision-candidate", re.compile(r"^>\s*\[!decision-candidate\]", re.MULTILINE)),
    ("open command", re.compile(r"^>\s*\[!todo\][^\n]*\n(?=>\s*\S)", re.MULTILINE)),
)
# A question callout's head line, and a ticked option line inside a callout.
_QUESTION_HEAD_RE = re.compile(r"^>\s*\[!question\]")
_TICKED_OPTION_RE = re.compile(r"^>\s*-\s*\[[xX]\]")
# Any callout's head line, which ends the callout above it.
_CALLOUT_HEAD_RE = re.compile(r"^>\s*\[!")
# The leftover kind of a ticked question its terminal writer has not folded yet.
_UNFOLDED_ANSWER = "unfolded answer"
_APPROVE_LINE_RE = re.compile(
    r"^>\s*-\s*\[[ x]\]\s*"
    r"(?:approve the whole document"
    r"|approve this and previous rounds"
    r"|approve and run to the end without stops"
    r"|approve without further validation)"
    r"[^\n]*\n"
    # a report box's label is matched whole, so an operator's task line that merely starts with it survives
    r"|^>\s*-\s*\[[ x]\]\s*"
    r"(?:accept as is, without fixes"
    r"|fix by the remarks"
    r"|принять как есть, без исправлений"
    r"|поправить по замечаниям)"
    r"[ \t]*\n",
    re.MULTILINE | re.IGNORECASE,
)
# frontmatter flag values that read as set, compared after lowercasing and trimming
_AFFIRMATIVE_VALUES = frozenset({ "true", "yes", "1" })
# Title of the status callout stamped on a document approved while a validation concern stays open.
APPROVED_WITH_CONCERNS_TITLE = "Document approved & finalized with outstanding concerns"
# Title of the status callout stamped on a document approved with no concern left open.
APPROVED_TITLE = "Document approved & finalized"
# Stderr refusal for a body still carrying operator callouts, filled with the file and the offending lines.
LEFTOVER_REFUSAL_TEMPLATE = "refused: unfolded operator callouts remain in {file} ({lines})\n"
# Stderr refusal for a document whose old journal nobody has sorted, filled with the file and the number of lines.
UNSORTED_REFUSAL_TEMPLATE = "refused: {count} line(s) of an old journal are not sorted in {file} (sort-journal)\n"
# Stdout notice for a document the transforms leave unchanged, filled with the file.
ALREADY_FINALIZED_TEMPLATE = "already finalized: {file}"


def read_document_edit_marker_style(file_path: Path) -> str:
  """
  Return the edit-marker style in effect for one document.

  The `review_marker_style` frontmatter pin — seeded at review entry — wins whenever it
  names a supported style, so a settings change mid-cycle never reaches an open review.

  Guarantees:
    - The edit-marker style stays pinned at the value seeded when the review cycle opened;
      a `review.edit_marker_style` settings change made mid-cycle never reaches an open review.

  Args:
    file_path: The document whose frontmatter pin and containing repo determine the style.

  Returns:
    The document's pinned `review_marker_style` when it is one of the supported styles;
    otherwise the `read_settings_edit_marker_style` fallback for the containing repo.
  """

  # Contract:
  # A review cycle's edit-marker style stays pinned at the value seeded when the cycle
  # opened; a `review.edit_marker_style` settings change made mid-cycle never reaches
  # an open review.

  # Domain(review.lifecycle):
  # # Edit-marker style pin for a review cycle
  # A review cycle fixes its edit-marker style the moment it opens, recording the value the
  # repository was configured with at that instant. Every later step of the cycle — dispatch,
  # markup stripping, finalize — reads that recorded value instead of the live configuration,
  # so a configuration change made mid-cycle never reaches a review already in progress. A
  # document whose recorded value is missing, empty, or not one of the supported styles falls
  # back to the repository's current configuration.

  try:
    meta, _ = _fm.parse(file_path.read_text(encoding = "utf-8"))
  except OSError:
    return read_settings_edit_marker_style(file_path)

  # the pin wins only when it names a style the stripper set actually supports;
  # anything else (absent, empty, unknown, wrong-case) falls through to settings
  pinned = meta.get(ReviewKey.MARKER_STYLE)
  if isinstance(pinned, str) and pinned in _edit_markup.SUPPORTED_STYLES:
    return pinned
  return read_settings_edit_marker_style(file_path)


def read_settings_edit_marker_style(file_path: Path) -> str:
  """
  Return the configured edit-marker style for a document.

  Args:
    file_path: The document whose nearest settings are consulted.

  Returns:
    The `review.edit_marker_style` value of the nearest directory carrying `.claude/lazy.settings.json`, never
    above the document's checkout, read with its local overlay merged on, or `"simple"` when no settings file is
    found, the settings are unreadable, or the key is absent.

  Raises:
    RuntimeError: When a settings file is found but no core CLI is resolvable.
  """
  # the nearest directory carrying a settings file, within the document's checkout, answers
  root = _core_settings.query_settings_root_for(file_path)

  # guard: no settings file on the way up — the default style
  if not (root / Paths.CLAUDE_DIR / Paths.SETTINGS_FILE).exists():
    return Style.SIMPLE

  # the settings are read with their local overlay merged on, as core reads them
  try:
    review = _core_settings.read_merged_sections(root, JobKey.REVIEW)[JobKey.REVIEW]
  except SettingsReadError:
    return Style.SIMPLE
  return review.get(JobKey.EDIT_MARKER_STYLE, Style.SIMPLE)


def _load_settings(settings_root: Path) -> dict:
  """
  Read the `review` section of the nearest settings root as core sees it, local overlay merged.

  Args:
    settings_root: The nearest settings root of the document, possibly a nested project.

  Returns:
    Settings-shaped dict holding the merged `review` section, or `{}` when the settings are unreadable.

  Raises:
    RuntimeError: When no core CLI is resolvable.
  """

  # Decision: one reader of the merged view, core's `settings-get --scope merged` through `core_settings`,
  # replacing the local copy of the file reader — the local overlay is honoured and every reader sees the same values

  # an unreadable settings layer resolves no review class, exactly as an absent one does
  try:
    return _core_settings.read_merged_sections(settings_root, JobKey.REVIEW)
  except SettingsReadError:
    return {}


def _section_ids_for_finalize(
    class_cfg: dict | None, *, concern_section_ids: set[str],
) -> set[str]:
  """
  Assemble the preserve section-id set one finalize pass needs.

  Terminal section-ids (keys under the class's `experts.terminal`) always survive the
  strip. A validation section survives only when its own section-id is among the concern
  section-ids — preserved verbatim, ownership tag included, so the surviving concern
  section keeps a visible author. A clean validation section never survives, even when
  another validation section carries a concern.

  Args:
    class_cfg: The document's matched review-class config, or `None` when no class
      matches (nothing to preserve beyond what `finalize_text` already keeps).
    concern_section_ids: Section-ids of the validation sections that themselves still carry a concern;
      empty unless the operator skipped validation.

  Returns:
    The terminal section-ids united with exactly `concern_section_ids`, naming the owned H1 sections
    that survive the finalize strip.
  """

  # Domain(review.lifecycle):
  # # Section survival at finalize
  # A review class distinguishes two kinds of authored section: a terminal kind whose writer
  # closes the review cycle, and a validation kind whose writer only matters while concerns
  # are still open. A terminal section always survives the finalize strip — it is the record
  # of the decision itself. Survival of a validation section is decided for each section on
  # its own, and only under the operator's skip-validation choice: a validation section that
  # itself still holds a concern survives, keeping its ownership tag verbatim so the author of
  # the concern stays visible. A validation section holding no concern, only scaffolding or the
  # no-concerns marker, is dropped even when another validation section of the same document
  # holds one, since nothing in it still needs explaining. When no validation section holds a
  # concern, the skip is a clean approval and every validation section is dropped. Without the
  # skip, finalize is likewise a clean approval and drops every validation section.

  experts_cfg = (class_cfg or {}).get(JobKey.EXPERTS) or {}
  return set(experts_cfg.get(Bucket.TERMINAL) or {}) | concern_section_ids


def _validation_owners(class_cfg: dict | None) -> list[tuple[str, str]]:
  """
  Return the ownership pair of every validation section the review class declares.

  Args:
    class_cfg: The document's matched review-class config, or `None` when no class matches.

  Returns:
    One `(flat expert name, section-id)` pair per section under the class's `experts.validation`, the flat
    name being the Obsidian-tag-safe form used in `#expert/<flat>/<section-id>` ownership tags. Empty when
    no class matches or the class declares no validation sections.
  """
  # the class's `experts.validation` map, section-id to expert entry; empty when no class or no validation
  validation_cfg = ((class_cfg or {}).get(JobKey.EXPERTS) or {}).get(Bucket.VALIDATION) or {}
  return [
      ( _parser.flatten_expert_name(entry.get(JobKey.NAME, "")), section_id )
      for section_id, entry in validation_cfg.items()
  ]


def _is_flag_set(meta: dict, key: str) -> bool:
  """
  Return whether a frontmatter flag holds an affirmative value.

  Args:
    meta: Parsed frontmatter dict of the document.
    key: Frontmatter key of the flag.

  Returns:
    `True` when the flag's value, case-insensitively and ignoring surrounding whitespace, is one of
    `true`, `yes`, `1`; `False` when it is absent or holds anything else.
  """
  return str(meta.get(key, "")).strip().lower() in _AFFIRMATIVE_VALUES


def finalize_text(
    text: str,
    *,
    style: str,
    preserve_section_ids: set[str] | None = None,
    with_concerns: bool = False,
    report: bool = False,
) -> str:
  """
  Apply the finalize transforms to `text` and return the result.

  Guarantees:
    - Calling this function again on text it has already finalized returns that text
      unchanged.

  Args:
    text: Full document text including YAML frontmatter and body.
    style: Edit-marker style passed to the strip-markers step.
    preserve_section_ids: Optional set of section-id strings (keys under
      `experts.terminal.<id>` / `experts.validation.<id>`) whose owned H1
      sections survive the strip. The caller passes the terminal section-ids plus only those
      validation section-ids whose own section still carries a concern; a clean validation
      section's id is never in the set, even when a sibling validation section holds a concern.
      Preserved sections keep their `#expert/<flat>/<id>` ownership-tag line.
    with_concerns: Whether at least one validation section still carries a concern under the
      operator's skip-validation choice. When `True`, stamp the `approved-with-concerns` status
      callout and result instead of the clean `approved` ones.
    report: Whether the document belongs to a report class. When `True`, the report's discussion block is
      removed; otherwise a section carrying the same tag is kept like any other.

  Returns:
    Finalized document text with review-machinery markers, transient frontmatter
    keys, and non-preserved expert sections removed. `review_result` is stamped only when the document's
    `review_approved` flag is affirmative. When the flag is present but not affirmative, any stale
    `review_result` and any stale `approved` or `approved-with-concerns` status callout are removed and nothing
    is stamped; an existing result is kept only when the flag is absent.
  """

  # Contract:
  # Calling this function again on text it has already finalized returns
  # that text unchanged; finalize is idempotent.

  # Domain(review.lifecycle):
  # # Terminal review outcome
  # A finalized document carries one terminal outcome — approved, or approved with concerns.
  # The outcome is approved with concerns when the operator's skip-validation choice is set on
  # the document and at least one validation section still holds a concern; otherwise it is
  # approved. Skipping validation with nothing raised is therefore a plain approval, and an
  # unskipped validation never ends in concerns. The outcome is recorded in two places, both
  # only when the document's approval flag is affirmative: as a frontmatter value other systems
  # treat as the signal that a review has just closed and their own follow-on action may now
  # run; and as a status callout placed above the document's first heading so a reader sees
  # the outcome without opening frontmatter or scanning history. A document whose approval flag
  # is present but not affirmative therefore gets neither the frontmatter value nor the
  # callout. Re-finalizing keeps an outcome already stamped, frontmatter value and callout alike,
  # only when the document carries no approval flag at all, as in a re-run on a document that was
  # already finalized. When the flag is present but not affirmative, both the frontmatter outcome
  # value and any status callout an earlier cycle left in the approved or approved with concerns
  # state are removed, and nothing new is stamped. A status callout in any other state, such as a
  # consumer's own disposition, is left alone, and so is an example of one inside a code fence,
  # which is literal content. The callout lives in its own status namespace,
  # distinct from the in-review callouts it replaces, and is upserted rather than accumulated. A
  # consumer that owns a richer terminal state of its own may overwrite the callout with its own
  # record once its action lands; this is only the review system's default.

  # split the document once; every step below rewrites either the frontmatter text or the body
  meta, body = _fm.parse(text)
  fm_text = text[: len(text) - len(body)]

  # Lift foreign `#protected/<owner>/...` sections out before the body-wide passes so their
  # bytes (including any inner HTML markers a `strip_markers(style="html")` pass would eat)
  # survive finalize verbatim; restored after the status callout is stamped. They are owned
  # by another plugin (the cross-plugin protected-section contract), not by review.
  body, protected_sections = _body.split_out_protected_sections(body)

  # erase the inline review machinery — edit markers, the waiting banner, the approve
  # checkbox line and the system callouts — none of it belongs to a finalized document
  body = _body.fold_edit_markers(body, style = style)
  # (a fenced example of any of them is literal content and is left alone)
  body = _parser.sub_outside_fences(_BANNER_RE, "", body, count = 1)
  body = _parser.sub_outside_fences(_APPROVE_LINE_RE, "", body)
  body = _parser.sub_outside_fences(_SYSTEM_CALLOUT_RE, "", body)

  # a report's discussion block answered the operator's remarks while the review ran; it ends with the review
  if report:
    body = _body.strip_discussion(body)

  # Drop section-writer artefacts (Routing, Final check, Implementation
  # risks, …) — every H1 with `#expert/<flat>/<section-id>` ownership
  # tag whose section-id is NOT in `preserve_section_ids`. History is
  # always kept. Pre-approve sections are already empty on the
  # operator's gesture; post-approve sections are guaranteed empty by
  # the revert-to-main rule, but defence-in-depth: strip unconditionally
  # so a stray scaffold (e.g. an empty `# Final check\n#expert/...\n`)
  # doesn't leak into the finalized document. Terminal-action section-
  # ids declared in `preserve_section_ids` survive — the post-
  # finalize transition strips them once its work is done.
  body = _body.strip_owned_h1_sections(body, preserve_section_ids=preserve_section_ids)

  # stamp the terminal-state status callout above the first H1 — upserted, so a re-finalize
  # never stacks a second one
  status = _status_callout_for_finalize(meta, with_concerns=with_concerns)
  if status is not None:
    body = _body.upsert_status_callout(body, **status)
  elif ReviewKey.APPROVED in meta:
    # approval flag present but not affirmative — a stale approved callout from an earlier cycle is dropped
    body = _body.strip_status_callouts_in_states(
        body, states = ( ResultValue.APPROVED, ResultValue.APPROVED_WITH_CONCERNS ),
    )

  # Restore the foreign protected sections lifted before the body-wide passes (verbatim).
  body = _body.restore_protected_sections(body, protected_sections)

  # Spec § Stage 7: strip ALL `review_*` keys from frontmatter. The
  # finalized document carries no review-machinery metadata — the
  # status callout above documents the outcome for humans, and the
  # consumer's apply transition (if any) sets its own status fields.
  # Order: status-callout decision was made above using the original
  # `meta` dict (still has `review_approved` / `review_skip_validation`),
  # so the strip below is safe to run after.
  # Idempotent: if the doc was already finalized (none of these keys
  # present), every unset_field is a no-op and the function returns
  # input bytes unchanged — the CLI's `already finalized` branch
  # detects via input == output.
  for key in [k for k in meta if k.startswith(ReviewKey.PREFIX) and k != ReviewKey.RESULT]:
    fm_text = _fm.unset_field(fm_text, key)

  # Drop the YAML frontmatter block entirely when no keys remain
  # between the fences. A finalized review doc whose original
  # frontmatter held only `review_*` keys ends up with `---\n---`
  # after the unset loop — that empty block is visual noise.
  # Consumer docs that carry non-review keys (`spec_role`,
  # `request_status`, `tags`, etc.) keep their non-empty
  # frontmatter unchanged. When emptied, `set_field` below
  # re-synthesizes a clean `---\nreview_result: <value>\n---`
  # block.
  if _fm.is_empty(fm_text):
    fm_text = ""

  # stamp the terminal `review_result` outcome last, so the `review_*` prefix strip above never
  # removes it; only real approval evidence stamps it, and a non-affirmative flag drops a stale one
  if _is_flag_set(meta, ReviewKey.APPROVED):
    result_value = ResultValue.APPROVED_WITH_CONCERNS if with_concerns else ResultValue.APPROVED
    fm_text = _fm.set_field(fm_text, ReviewKey.RESULT, result_value)
  elif ReviewKey.APPROVED in meta:
    # approval flag present but not affirmative — a stale outcome from an earlier cycle is dropped
    fm_text = _fm.unset_field(fm_text, ReviewKey.RESULT)
    if _fm.is_empty(fm_text):
      fm_text = ""
  elif meta.get(ReviewKey.RESULT, "").strip() in (ResultValue.APPROVED, ResultValue.APPROVED_WITH_CONCERNS):
    # Idempotent re-run — preserve existing key (set_field call is
    # a byte-identical no-op when the value already matches).
    fm_text = _fm.set_field(fm_text, ReviewKey.RESULT, meta[ReviewKey.RESULT].strip())

  # reassemble the two halves the steps above rewrote independently
  return fm_text + body


def find_all_leftover_callouts(text: str, terminal_section_ids: Collection[str] = ()) -> list[tuple[int, str]]:
  """
  Report every operator-facing block that must not survive into a finalized document.

  Args:
    text: Full document text, frontmatter included.
    terminal_section_ids: Section-ids of the class's terminal sections, whose ticked questions are answers still
      owed a fold.

  Returns:
    `(line, kind)` pairs, 1-based line numbers in `text`, one per `[!decision-candidate]`
    callout (answered or not), per `[!todo]` callout with a non-empty body, tagged or not, and per
    `[!question]` callout with a ticked option inside a terminal section, all scanned outside code fences.
    Empty when the document is clean.
  """
  _meta, body = _fm.parse(text)
  fm_lines = text[: len(text) - len(body)].count("\n")
  scan_body = _parser.strip_code_fences(body)
  found: list[tuple[int, str]] = []
  for kind, pattern in _LEFTOVER_CALLOUT_RES:
    for match in pattern.finditer(scan_body):
      found.append((fm_lines + scan_body.count("\n", 0, match.start()) + 1, kind))

  # a ticked question inside a terminal section is an answer its writer still owes a fold
  found.extend(
      ( fm_lines + line, _UNFOLDED_ANSWER ) for line in _find_unfolded_answers(scan_body, set(terminal_section_ids))
  )
  return sorted(found)


def _find_unfolded_answers(body: str, terminal_section_ids: set[str]) -> list[int]:
  """
  Find the ticked questions standing inside terminal sections.

  Args:
    body: Document body with code fences already blanked.
    terminal_section_ids: Section-ids of the class's terminal sections.

  Returns:
    The 1-based line numbers, in `body`, of each such question's head line.
  """

  # Domain(review.lifecycle):
  # # A ticked question in a terminal section holds finalize
  # A terminal section is the record of a decision a downstream step acts on after the review closes, and the
  # operator gives that decision by ticking an option of the terminal writer's question. The tick is not yet the
  # record: the terminal writer folds it into the section's settled content and retires the question. Finalize strips
  # every question, so a ticked one still standing would vanish with the operator's answer unread, and the downstream
  # step would act on whatever the section said before. Finalize therefore refuses while any terminal section still
  # holds a ticked question; an unticked one, or one outside the terminal sections, does not hold it.

  found: list[int] = []
  headings = _parser.find_all_h1_headings(body)
  for index, ( start, _end, _title ) in enumerate(headings):
    stop = headings[index + 1][0] if index + 1 < len(headings) else len(body)
    section = body[start:stop]
    owner = _body.owner_of_section(section.split("\n", 1)[1] if "\n" in section else "")

    # guard: only a section a terminal writer owns holds answers that writer owes
    if owner is None or owner[1] not in terminal_section_ids:
      continue

    # each question is read over its quoted lines, up to the next callout or the first unquoted line
    lines = section.split("\n")
    first_line = body.count("\n", 0, start) + 1
    for row, line in enumerate(lines):
      # guard: a line that opens no question starts no answer
      if not _QUESTION_HEAD_RE.match(line.strip()):
        continue
      end = row + 1
      while end < len(lines) and lines[end].startswith(">") and not _CALLOUT_HEAD_RE.match(lines[end].strip()):
        end += 1
      if any(_TICKED_OPTION_RE.match(quoted.strip()) for quoted in lines[row + 1:end]):
        found.append(first_line + row)
  return found


def _status_callout_for_finalize(meta: dict, *, with_concerns: bool = False) -> dict | None:
  """
  Return the status-callout kwargs the finalize transform should stamp on a document.

  Consumer-specific statuses (request accepted / rejected) are handled by the
  consumer's apply transition — this function only covers the generic review-side
  outcome.

  Args:
    meta: Parsed frontmatter dict for the document being finalized.
    with_concerns: Whether the operator skipped further validation while a validation section
      still carries a concern. When `True`, use the `approved-with-concerns` variant so the
      callout reflects that the document was approved with that concern left open.

  Returns:
    A dict with `state`, `marker`, `title`, and `body_lines` keys suitable for passing
    to `_body.upsert_status_callout`, or `None` when the document has no affirmative approval
    flag and therefore no terminal status to record.
  """
  # no affirmative approval flag — no terminal status to record
  if not _is_flag_set(meta, ReviewKey.APPROVED):
    return None
  if with_concerns:

    # Decision: marker success, not info — approved is approved, both approve outcomes wear
    # the same green; the concerns live in the state token and title, not in the colour

    # the concerns outcome differs from the clean approve only in state token and title
    return {
        JobKey.STATE:      ResultValue.APPROVED_WITH_CONCERNS,
        JobKey.MARKER:     "success",
        JobKey.TITLE:      APPROVED_WITH_CONCERNS_TITLE,
        JobKey.BODY_LINES: (),
    }
  return {
      JobKey.STATE:      ResultValue.APPROVED,
      JobKey.MARKER:     "success",
      JobKey.TITLE:      APPROVED_TITLE,
      JobKey.BODY_LINES: (),
  }


def _commit_final(repo: Path, file_path: Path, extra_paths: tuple[str, ...] = ()) -> str:
  """
  Commit the finalized state of `file_path` under the review bot identity.

  Args:
    repo: Root of the checkout the document sits in.
    file_path: The finalized document.
    extra_paths: Repo-relative paths committed with it.

  Returns:
    Full SHA of the new commit.

  Raises:
    GitOpsError: When the commit fails.
  """
  return _git_ops.commit_final(
      repo, file_path,
      author={JobKey.NAME: BotIdentity.NAME, JobKey.EMAIL: BotIdentity.EMAIL},
      # waiver: one-off human-facing message
      message="review: finalize",
      extra_paths = extra_paths,
  )


def query_repo_root_for(file_path: Path) -> Path:
  """
  Return the root directory of the git checkout containing `file_path`.

  Args:
    file_path: The document whose checkout is resolved.

  Returns:
    The root of the checkout the document sits in, a linked worktree's own root inside one; the document's own
    folder when it is not inside a git repository.
  """
  # the checkout git names for the document's folder, else the folder itself
  return _review_locator.query_checkout_toplevel(file_path.parent)


def main(argv: list[str]) -> int:
  """
  Finalize a fully-approved review document from the command line.

  The document is finalized in the checkout it sits in, and committed unless `--no-commit` is given.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code of the finalize: 0 on success or when already finalized, 2 when the file is not found, 3 when the body
    still carries a decision-candidate, an open operator command or a ticked question in a terminal section, or an
    old journal of a document under review is not sorted.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog="lazy-review.finalize")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file", type=Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--no-commit", action="store_true")
  args = parser.parse_args(argv)
  file_path: Path = args.file.resolve()

  # the document is finalized in the checkout it sits in
  return finalize_file(query_repo_root_for(file_path), file_path, commit = not args.no_commit)


def fold_text(text: str, *, style: str) -> str:
  """
  Fold the edit marks of a document's body into final text.

  Args:
    text: The document's full text; its line ending and its frontmatter are kept.
    style: The edit-marker style.

  Returns:
    The folded text, the same text when it holds no mark.

  Raises:
    ValueError: When the style is unknown.
  """
  lf_text, ending = _atomic_io.to_lf(text)
  body = _fm.parse(lf_text)[1]
  folded = _body.fold_edit_markers(body, style = style)
  return text if folded == body else _atomic_io.restore_ending(lf_text[: len(lf_text) - len(body)] + folded, ending)


def finalize_file(repo: Path, file_path: Path, *, commit: bool = True) -> int:
  """
  Finalize one fully-approved review document on disk.

  The document is stamped `review_result: approved-with-concerns` only when the operator chose to skip
  further validation and at least one validation section of the document's review class still carries a
  concern; then only the validation sections that themselves carry a concern survive, and a clean
  validation section is dropped even when a sibling holds a concern. Every other approval is stamped
  `approved` and keeps no validation section. A document of a report class also loses its discussion block.

  The review log is removed, and its lines that record something turned down or taken out move into the history,
  which lies in the document or, for a document split into parts, in `history.md` beside it.

  Guarantees:
    - When the body still carries a decision-candidate, an open operator command, or a ticked question inside a
      terminal section of its class, nothing is written and stderr names each such line.
    - A document under review that holds lines of an old journal nobody has sorted is refused with exit `3`, and
      nothing is changed.
    - When the history lies in its own file, a failed write or commit puts both that file and the document back.
    - The review's markup leaves every part of a split document in the same commit; a leftover in a part refuses
      the call like one in the document, and a failed write or commit puts every part back.

  Notes:
    - Clears the document's runtime job markers when it writes.
    - A separate history file is written and committed with the document.
    - With `commit` false the document is finalized on disk and left uncommitted.

  Args:
    repo: Root of the checkout the document sits in.
    file_path: The review document.
    commit: Whether the finalized document is committed.

  Returns:
    Exit code: 0 on success or when already finalized, 2 when the file is not found, 3 when the body still carries
    a decision-candidate, an open operator command, or a ticked question inside a terminal section, or when a
    document under review holds lines of an old journal nobody has sorted.

  Raises:
    RuntimeError: When the history cannot be settled: the core CLI cannot be found or refuses a line, or the
      document's language cannot be resolved.
    OSError: When the document or its history file cannot be read or written.
    GitOpsError: When the commit fails.
    WorkerTerminated: When the runtime asked the worker to stop.
  """

  # Contract:
  # When the body still carries a decision-candidate, an open operator command, or a ticked question inside a
  # terminal section of the document's class, the call exits 3 and changes nothing: the document is not written,
  # its job markers are not cleared and nothing is committed.
  # The refusal names every such leftover by line and kind on stderr, so the caller can fold them and finalize again.

  # Contract:
  # A document under review that holds lines of an old journal nobody has sorted is refused with exit `3`, and
  # nothing is changed: no file is written, job markers stay and nothing is committed.

  # Contract:
  # When the history lies in its own file, a failed write or commit MUST put BOTH files back as they were: the
  # document and the history file, a history file that did not exist being removed.

  # guard: nothing to finalize — the named file does not exist
  if not file_path.exists():
    sys.stderr.write(f"file not found: {file_path}\n")
    return 2

  # the document is read once, as written on disk, and its class resolved from its repo's review settings
  original = _atomic_io.read_text(file_path)
  settings_root = _core_settings.query_settings_root_for(file_path)
  settings = _load_settings(settings_root)
  class_cfg = _doc_class.class_for_file(settings, settings_root, file_path)
  terminal_ids = set(((class_cfg or {}).get(JobKey.EXPERTS) or {}).get(Bucket.TERMINAL) or {})

  # guard: a questionnaire the writer never folded must not ship inside an approved document, nor inside a part of it
  parts = { part: _atomic_io.read_text(part) for part in _parts.list_parts(file_path) }
  changed = set(_parts.list_changed(file_path))
  is_refused = False
  for path, text in { file_path: original, **parts }.items():
    if leftovers := find_all_leftover_callouts(text, terminal_ids):
      lines = ", ".join(f"line {line}: {kind}" for line, kind in leftovers)
      sys.stderr.write(LEFTOVER_REFUSAL_TEMPLATE.format(file = path, lines = lines))
      is_refused = True
  if is_refused:
    # waiver: process exit code, not a domain constant
    return 3

  # work on an LF copy of the document
  lf_text, ending = _atomic_io.to_lf(original)
  meta, body_text = _fm.parse(lf_text)

  # guard: an old journal is sorted by somebody who reads it before the review that opened over it can close
  if any(key.startswith(ReviewKey.PREFIX) and key != ReviewKey.RESULT for key in meta) and (
      unsorted := _journal.find_all_unsorted(lf_text)):
    sys.stderr.write(UNSORTED_REFUSAL_TEMPLATE.format(file = file_path, count = len(unsorted)))
    # waiver: process exit code, not a domain constant
    return 3

  # under the operator's skip-validation choice, each validation section that still carries a concern
  # survives on its own; with none of them raising one the skip is a plain approve
  concern_section_ids = {
      owner[1] for owner in _validation_owners(class_cfg) if _body.has_section_concerns(body_text, owner)
  } if _is_flag_set(meta, ReviewKey.SKIP_VALIDATION) else set()
  settled = _journal.settle(repo, file_path, lf_text)
  new_text = finalize_text(
      settled.text, style = read_document_edit_marker_style(file_path),
      preserve_section_ids = _section_ids_for_finalize(class_cfg, concern_section_ids = concern_section_ids),
      with_concerns = bool(concern_section_ids),
      report = _doc_class.is_report_class(settings, settings_root, file_path),
  )
  new_text = _atomic_io.restore_ending(new_text, ending)

  # the review's markup leaves the parts too; the outcome is stamped on the document alone
  style = read_document_edit_marker_style(file_path)
  cleaned: dict[Path, str] = {}
  for part, text in parts.items():
    lf_part, part_ending = _atomic_io.to_lf(text)
    clean = _atomic_io.restore_ending(finalize_text(lf_part, style = style), part_ending)
    if clean != text:
      cleaned[part] = clean

  # already finalized — the transforms changed nothing, so nothing to write or commit
  if new_text == original and not cleaned:
    print(ALREADY_FINALIZED_TEMPLATE.format(file = file_path))
    return 0

  # a history in its own file and the parts go with the document or not at all, so a stop asked for meanwhile waits
  # for all of them; a lone document is put back by the caller, and a stop needs no wait
  history_file = settled.history_path
  earlier = _atomic_io.read_text(history_file) if history_file is not None and history_file.is_file() else None
  companions = [ *cleaned, *([] if history_file is None else [ history_file ]) ]
  with TerminationHold.hold() if companions else contextlib.nullcontext():
    try:
      if history_file is not None and settled.history_text is not None:
        _atomic_io.write_text_atomic(history_file, settled.history_text)
      for part, text in cleaned.items():
        _atomic_io.write_text_atomic(part, text)
      sha = _write_finalized(repo, file_path, new_text, companions, commit = commit)
    except Exception:
      # the moved lines would be in neither file, and the document half finalized, if only some were put back
      if companions:
        _atomic_io.write_text_atomic(file_path, original)
        for part in cleaned:
          _atomic_io.write_text_atomic(part, parts[part])
      if history_file is not None:
        if earlier is None:
          history_file.unlink(missing_ok = True)
        else:
          _atomic_io.write_text_atomic(history_file, earlier)
      raise

  # a file the author could not shorten is split now that its review is over
  if commit:
    writer = next(iter(_doc_class.resolve_main_writers(file_path, None) or ()), None)
    _size_gate.request_split(file_path, [ part for part in parts if part in changed ], writer)

  # what was done is said in one line
  print(f"finalized: {file_path} ({sha[:7]})" if sha else f"finalized (uncommitted): {file_path}")
  return 0


def _write_finalized(
    repo: Path, file_path: Path, text: str, companions: list[Path], *, commit: bool,
) -> str | None:
  """
  Write a finalized document and commit it with the files written beside it.

  Args:
    repo: Root of the checkout the document sits in.
    file_path: The document.
    text: The finalized text.
    companions: The files already written with it: its history file and its parts.
    commit: Whether to commit.

  Returns:
    The sha of the commit, or `None` when none was asked for.

  Raises:
    OSError: When the document cannot be written.
    GitOpsError: When the commit fails.
  """
  _atomic_io.write_text_atomic(file_path, text)

  # the finalized document carries no review machinery, and its runtime job markers are part
  # of that machinery — a stale one would paint the next cycle's banner from a dead job
  _job_markers.clear(repo, file_path)

  # the caller asked for an uncommitted finalize — stop before the commit
  if not commit:
    return None
  extras = tuple(path.relative_to(repo).as_posix() for path in companions)
  return _commit_final(repo, file_path, extras)


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
