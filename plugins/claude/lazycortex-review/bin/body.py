"""
Reassemble an agent reply onto the operator's document, per role.

Together with :mod:`reapply`, this module is half of the ownership-isolation contract: anything the agent
must not edit is mechanically restored from the operator's document.

:func:`reassemble` grafts the agent's reply onto the operator's current state:

- `phase="main"` — the body comes from the agent; owned meta-sections, history, and banner come from the
  operator.
- `phase="section"` — the body comes from the operator (any agent body edit is ignored); only the writer's
  owned section is taken from the agent.

Frontmatter overlay keys are applied exactly as the caller passes them.

The module also offers section-level helpers: status-callout upsert and strip, owned-section stripping,
protected-section lift and restore, answered-question stripping, discussion-block removal, and
edit-marker folding.
"""
from __future__ import annotations

import re

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import edit_markup as _edit_markup  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import frontmatter as _fm  # pylint: disable=import-error
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # pylint: disable=import-error,deprecated-module
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from keys import Phase, Position, Tag  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection, Mapping, Sequence


# ----------------------------------------------------------- internals


# Strip block: banner + any trailing blank lines. Every banner-state
# tag from spec § Top banner: in-process / action-needed / ready /
# finalizing, plus the retired `concerns-decision` pause banner, never a state: a legacy one at
# the top of the operator body is carried forward until the next banner repaint replaces it.
_BANNER_BLOCK_RE = re.compile(
    r"(?ms)"
    r"^>\s*\[!\w+\][^\n]*"
    r"#review/(?:in-process|action-needed|ready|finalizing|concerns-decision)"
    r"[^\n]*\n"
    r"(?:>[^\n]*\n)*"
    r"(?:\n)*"
)

# Obsidian-style single-line hashtag: `#` followed by an alphanumeric
# tag path (letters, digits, `_`, `-`, `/`). Excludes markdown ATX
# heading markers (`## Heading`, `### Sub`) — those have a space
# after the `#`s and therefore do not match. The first char after `#`
# must be a letter (Obsidian's tag rule).
_TAG_LINE_RE = re.compile(r"^#[A-Za-z][\w/\-]*$")


def _strip_banner(body: str) -> str:
  """
  Remove the top banner callout block from `body`.

  Returns:
    `body` with the leading banner block removed, or `body` unchanged when no banner is present.
  """
  return _parser.sub_outside_fences(_BANNER_BLOCK_RE, "", body, count = 1)


def _enumerate_h1_spans(body: str) -> list[tuple[int, int, str, str]]:
  """
  Return a list of span tuples for each H1 section in `body`.

  Returns:
    List of `(start, end, title, heading_line)` tuples where `end` is the start of the next H1
    or `len(body)`; a `# ` line inside a code fence is content, never a heading.
  """
  headings = _parser.find_all_h1_headings(body)
  spans: list[tuple[int, int, str, str]] = []
  for i, (start, match_end, title) in enumerate(headings):
    line_end = body.find("\n", match_end)
    heading_line = body[start:line_end if line_end != -1 else len(body)]
    end = headings[i + 1][0] if i + 1 < len(headings) else len(body)
    spans.append((start, end, title, heading_line))
  return spans


def _owner_of_section(section_body: str) -> tuple[str, str] | None:
  """
  Parse the ownership tag from the first non-empty line of `section_body`.

  Only the 2-part `#expert/<flat_name>/<section_id>` form qualifies as identifiable ownership —
  used when a specific section writer's section must be addressed by owner identity (e.g. for
  the section-writer reapply path and `section_layout` position lookup).

  To test whether a section is foreign-owned and must be preserved through a main-writer round,
  use the broader tag predicate that recognises any tag-on-first-content-line marker, not just
  the 2-part `#expert/...` form. Spec inv 8 — main writer protects every tagged H1 section
  regardless of who put the tag.

  Returns:
    `(flat_name, section_id)` when the first non-empty line is a well-formed 2-part ownership
    tag, or `None` when no tag line is found or the tag is malformed.
  """
  for line in section_body.split("\n"):
    stripped = line.strip()

    # leading blank lines are passed over so the tag is matched on the first line with content
    if not stripped:
      continue

    # guard: first content line lacking the #expert/ prefix means no ownership tag — bail.
    if not stripped.startswith(Tag.EXPERT_PREFIX):
      return None
    rest = stripped[len(Tag.EXPERT_PREFIX):].strip()
    parts = rest.split("/")

    # guard: a well-formed ownership tag is exactly 2 slash-parts; anything else is malformed.
    if len(parts) != 2:
      return None
    flat_name, section_id = parts[0].strip(), parts[1].strip()

    # guard: both parts must be non-empty for a valid owner; an empty half is malformed.
    if not flat_name or not section_id:
      return None
    return (flat_name, section_id)
  return None


def owner_of_section(section_body: str) -> tuple[str, str] | None:
  """
  Parse the ownership tag from the first non-empty line of `section_body`.

  Args:
    section_body: Text of the section whose ownership tag is being read.

  Returns:
    `(flat_name, section_id)` when the first non-empty line is a well-formed 2-part ownership
    tag, or `None` when no tag line is found or the tag is malformed.
  """
  return _owner_of_section(section_body)


def _section_tag_line(section_body: str) -> str | None:
  """
  Return the section's tag line — its first non-empty content line when that line is a tag.

  The tag line is the section's identity under spec inv 8 (`#expert/<flat>/<id>`,
  `#protected/<owner>/<region>`, `#consumer/<...>`): two sections carrying the same tag line
  are two instances of the same section.

  Returns:
    The stripped tag line when the first non-empty content line is a single-line Obsidian
    hashtag, or `None` when the section is untagged.
  """
  for line in section_body.split("\n"):
    stripped = line.strip()

    # leading blank lines are passed over so the tag is matched on the first line with content
    if not stripped:
      continue
    return stripped if _TAG_LINE_RE.match(stripped) else None
  return None


def _is_section_tagged(section_body: str) -> bool:
  """
  Report whether the section's first non-empty content line is an Obsidian-style single-line
  hashtag (`#expert/...`, `#review/...`, `#protected/...`, `#consumer/<...>`, etc.).

  Tagged H1 sections belong to someone other than the main writer (a validation writer, a
  terminal writer, a protected cross-plugin section, a downstream consumer's overlay) and the
  main writer's reapply must not drop or rewrite them. Spec inv 8.

  Notes:
    - Only single-line Obsidian tags qualify. ATX heading markers (`## Premise`, `### Sub`)
      are excluded because they always have whitespace between the hashes and the text
      (Bug 69 — the prior form matched any `#`-leading line and caused section duplication
      in the reassembly pipeline).

  Returns:
    `True` when the first non-empty content line is a single-line Obsidian hashtag,
    `False` otherwise.
  """

  # Domain(review.markup):
  # # A section's ownership tag is its identity
  # Any first content line shaped like a single-line hashtag marks its whole section as
  # belonging to someone other than the main writer — a validation writer, a terminal writer,
  # a cross-plugin overlay, or a downstream consumer — regardless of whether the tag names a
  # specific owner. Only the two-part expert-and-section form identifies exactly who owns a
  # section; every other tagged section is still foreign and must be protected the same way,
  # because ownership and protection are separate questions — a section can be off-limits to
  # the main writer without the main writer being able to say whose it is.

  for line in section_body.split("\n"):
    stripped = line.strip()

    # leading blank lines are passed over so the tag is matched on the first line with content
    if not stripped:
      continue
    return bool(_TAG_LINE_RE.match(stripped))
  return False


def _is_foreign_section(section_body: str) -> bool:
  """
  Report whether a section belongs to someone other than the main writer.

  Args:
    section_body: Section text below its H1 heading line.

  Returns:
    True when the section is tagged and the tag is not the discussion-block tag, False otherwise.
  """

  # Domain(review.markup):
  # # A report's discussion block is the main writer's
  # A report under review gathers the operator's remarks and the main writer's answers in one top-level section
  # at the end of the report, the discussion block. The block is recognised by its tag on the section's first
  # line with content, never by its heading, which is written in the document's language. It is tagged so that
  # it can be found and removed, yet it is the main writer's own content: a main-writer round takes it from the
  # writer's reply like the rest of the body, and a section writer's round leaves it where it stands.

  return _is_section_tagged(section_body) and _section_tag_line(section_body) != Tag.DISCUSSION


def _drop_sections(
    body: str,
    *,
    drop_owned: bool,
    drop_history: bool,
) -> str:
  """
  Remove the H1 sections of `body` that match the policy.

  When `drop_owned` is `True`, any section whose first non-empty content line is a tag
  (spec inv 8) is removed. This covers any foreign-owned overlay — they are not "main writer's body" —
  including ownerless tagged sections (`#protected/...`, `#consumer/...`), which are always
  removed under the policy. A report's discussion block is the main writer's body and is kept.
  When `drop_history` is `True`, each of the review's journals, recognised by its ownership tag and never by its
  title, is also removed.

  Args:
    body: Document body (no frontmatter).
    drop_owned: Whether tagged sections other than the discussion block are removed.
    drop_history: Whether the review's journals are removed.

  Returns:
    `body` with the matching H1 sections removed; preamble content before the first H1
    is always preserved.
  """
  spans = _enumerate_h1_spans(body)
  # guard: no H1 section at all — nothing to remove
  if not spans:
    return body
  keep_ranges: list[tuple[int, int]] = []

  # preamble (anything before first H1) always kept.
  if spans[0][0] > 0:
    keep_ranges.append((0, spans[0][0]))
  for start, end, _title, _heading in spans:
    section_text = body[start:end]
    section_body_only = section_text[len(_heading_line_for(start, end, body)):]

    # a journal of the review is governed solely by drop_history — never by the drop_owned
    # policy, even though the historian's tag is ownerless.
    if _parser.is_journal_section(section_body_only):
      if not drop_history:
        keep_ranges.append((start, end))
      continue

    # under drop_owned policy, every foreign tagged section is removed, ownerless ones (#protected/...) included
    if drop_owned and _is_foreign_section(section_body_only):
      continue
    keep_ranges.append((start, end))
  return "".join(body[s:e] for s, e in keep_ranges)


def _heading_line_for(start: int, end: int, body: str) -> str:
  """
  Return the heading line (including its newline terminator) for the H1 section at `[start, end)`.

  Returns:
    The heading line text including the trailing newline, or the entire range when no newline
    exists within the span.
  """
  line_end = body.find("\n", start)
  if line_end == -1 or line_end >= end:
    return body[start:end]
  return body[start:line_end + 1]


# Approve-checkbox lines inside the ready banner. Already covered by
# banner-block stripping above, but kept as a safety net when a stale
# checkbox sits outside a banner. Covers the four English gesture labels:
# the one-box approve and the three post-validation gestures, and the two boxes
# of a report class's banner in English and Russian.
_APPROVE_LINE_RE = re.compile(
    r"^>\s*-\s*\[[ x]\]\s*(?:approve(?:\s+the\s+whole\s+document|\s+this\s+and\s+previous\s+rounds"
    r"|\s+and\s+run\s+to\s+the\s+end\s+without\s+stops|\s+without\s+further\s+validation)[^\n]*"
    # a report box's label is matched whole, so an operator's task line that merely starts with it survives
    r"|(?:accept\s+as\s+is,\s+without\s+fixes|fix\s+by\s+the\s+remarks"
    r"|принять\s+как\s+есть,\s+без\s+исправлений|поправить\s+по\s+замечаниям)[ \t]*)$",
    re.MULTILINE | re.IGNORECASE,
)


# ------------------------------------------------------- reassemble api


def _extract_section_by_owner(body: str, owner: tuple[str, str]) -> str | None:
  """
  Extract the full text of the H1 section owned by `owner`.

  Returns:
    The section text from the heading line through the next H1 or EOF, or `None` when no
    section with that owner exists.
  """
  spans = _enumerate_h1_spans(body)
  for start, end, _title, _heading in spans:
    section_text = body[start:end]
    heading_len = len(_heading_line_for(start, end, body))
    owner_pair = _owner_of_section(section_text[heading_len:])
    if owner_pair == owner:
      return section_text
  return None


def section_content_for_owner(body: str, owner: tuple[str, str]) -> str | None:
  """
  Return the markdown body of `owner`'s owned H1 section with the heading line and the
  ownership-tag line stripped.

  Lets callers inspect the section content apart from its scaffolding.

  Returns:
    The section content with heading and ownership-tag lines removed, or `None` when no
    such section exists.
  """
  section_text = _extract_section_by_owner(body, owner)
  # guard: no section owned by `owner`
  if section_text is None:
    return None
  heading_line = _heading_line_for(0, len(section_text), section_text)
  rest = section_text[len(heading_line):]

  # strip the leading ownership tag line. Tag may sit on the first
  # non-empty line; preserve blank lines around it for the caller's
  # whitespace check (see `has_section_concerns`).
  lines = rest.split("\n")
  out_lines: list[str] = []
  tag_consumed = False
  for line in lines:
    if not tag_consumed and line.strip().startswith(Tag.EXPERT_PREFIX):
      tag_consumed = True
      continue
    out_lines.append(line)
  return "\n".join(out_lines)


_APPROVE_MARKER_RE = re.compile(
    r"^>\s*\[!check\]\s+No concerns\s*$",
    re.MULTILINE,
)


def has_section_concerns(body: str, owner: tuple[str, str]) -> bool:
  """
  Report whether `owner`'s owned section contains content beyond scaffolding.

  Scaffolding consists of the H1 heading, the ownership-tag line, and the approve-marker
  callout `> [!check] No concerns` (spec invariant 6). The approve marker is auto-inserted
  when a section-writer returns `outcome=empty` or an empty result file (spec invariant 12)
  — it signals "no concerns" and must not count as substance, otherwise a conceptually
  empty response would be mistaken for a section awaiting attention.

  Returns:
    `True` when the section exists and contains non-whitespace content beyond scaffolding;
    `False` otherwise.
  """

  # Domain(review.markup):
  # # Scaffolding is not a concern
  # An owned section that carries only its heading, its ownership tag, and the deterministic
  # no-concerns marker holds no operator-facing content, even though the section is not
  # literally empty. Only content beyond that scaffolding counts as a genuine concern; a
  # section auto-marked "no concerns" because its writer had nothing to raise must never be
  # mistaken for a section awaiting attention, or every re-approval would loop back into
  # validation forever.

  content = section_content_for_owner(body, owner)
  # guard: no section owned by `owner` — nothing to raise a concern
  if content is None:
    return False
  stripped = _APPROVE_MARKER_RE.sub("", content)
  return any(line.strip() for line in stripped.split("\n"))


_STATUS_CALLOUT_BLOCK_RE = re.compile(
    r"(?ms)^>\s*\[![\w-]+\][^\n]*#status/[\w-]+[^\n]*\n(?:>[^\n]*\n)*(?:\n)*"
)


def strip_status_callout(body: str) -> str:
  """
  Remove the top-of-body `#status/<state>` callout block when present.

  Used when re-opening a previously-finalized document for a fresh review cycle: the
  prior cycle's terminal landing-marker is no longer applicable while the doc is back in
  active review. Mirrors the frontmatter side of the re-open (clearing `review_result`)
  on the body side. Idempotent: a body without a `#status/<x>` callout is returned
  unchanged.

  Returns:
    `body` with the leading `#status/<state>` callout block removed and any leading
    blank lines normalised.
  """
  return _parser.sub_outside_fences(_STATUS_CALLOUT_BLOCK_RE, "", body, count = 1).lstrip("\n")


def strip_every_status_callout(body: str) -> str:
  """
  Remove every `#status/<state>` callout block from a body, whatever its state and wherever it sits.

  Guarantees:
    - A callout inside a code fence survives verbatim.
    - A body without a `#status/<state>` callout outside fences is returned unchanged.

  Args:
    body: Document body text, without frontmatter.

  Returns:
    `body` without any `#status/<state>` callout block outside fences.
  """

  # Contract:
  # A callout inside a code fence MUST survive verbatim, and a body with no status callout outside fences MUST be
  # returned unchanged.

  # fenced examples of a status callout are literal content and stay
  return _parser.sub_outside_fences(_STATUS_CALLOUT_BLOCK_RE, "", body)


def strip_status_callouts_in_states(body: str, *, states: Collection[str]) -> str:
  """
  Remove every `#status/<state>` callout block whose state is one of `states`.

  Callouts of any other state are left verbatim, and fenced code blocks are never touched, so a status
  callout shown as an example inside a fence stays.

  Guarantees:
    - A `#status/<state>` callout whose state is not in `states` survives verbatim.
    - A callout inside a code fence survives verbatim, whatever its state.

  Args:
    body: Document body text, without frontmatter.
    states: State names to drop, each the part after `#status/` in a callout's tag.

  Returns:
    `body` without the callout blocks whose state is in `states`.
  """

  # Contract:
  # A `#status/<state>` callout whose state is not in the given set MUST survive this call
  # verbatim, and a callout inside a code fence MUST survive verbatim whatever its state.

  def _drop_if_listed(match: re.Match[str]) -> str:
    # the callout's state is the tag token on its head line; other states are kept verbatim
    head_tokens = match.group(0).split("\n", 1)[0].split()
    state = next(
        ( tok.removeprefix(Tag.STATUS_PREFIX) for tok in head_tokens if tok.startswith(Tag.STATUS_PREFIX) ), "",
    )
    return "" if state in states else match.group(0)

  # fenced examples of a status callout are literal content and stay
  return _parser.sub_outside_fences(_STATUS_CALLOUT_BLOCK_RE, _drop_if_listed, body)


def upsert_status_callout(
    body: str,
    *,
    state: str,
    marker: str,
    title: str,
    body_lines: Sequence[str] = (),
) -> str:
  """
  Place or replace the terminal-state status callout at the top of `body`.

  The callout is inserted at the very start of `body`, followed by exactly one blank line. It
  carries a `#status/<state>` tag in its own namespace, not under `#review/<x>`: the
  finalize-time system-callout strip removes `#review/` callouts only, so the status
  record survives as the terminal artifact the operator sees on opening a finalized
  document. The namespace is also intentionally generic because consumer apply transitions
  (e.g. setting `accepted` / `rejected` / `spawned`) write into the same callout slot —
  those values are not review-internal scaffolding.

  Idempotent: the first `#status/<x>` callout block found in `body` outside fenced code is
  removed before the new one is inserted.

  Returns:
    `body` with the status callout inserted or replaced at the top.
  """

  # Domain(review.markup):
  # # Terminal status lives outside the review-state namespace
  # A finished document's landing marker is tagged in its own namespace, never inside the
  # review-state namespace that carries the active round's banner. A cycle boundary strips
  # every review-state callout but leaves the landing marker in place, so the record of how a
  # finalized document was resolved survives for the operator to see, and a downstream
  # consumer recording its own disposition of the document writes into that same slot rather
  # than inventing a second one.

  body_no_old = _parser.sub_outside_fences(_STATUS_CALLOUT_BLOCK_RE, "", body, count = 1).lstrip("\n")
  head = f"> [!{marker}] {title} #status/{state}"
  extras = [f"> {line}" for line in body_lines]
  callout = "\n".join([head, *extras]) + "\n"
  return callout + "\n" + body_no_old


def strip_owned_h1_sections(
    body: str,
    *,
    preserve_section_ids: set[str] | None = None,
) -> str:
  """
  Remove every owned H1 section from `body`, keeping unowned sections and the review's journals.

  The review's journals are always kept although they carry ownership tags. Sections without an
  ownership tag are kept. `preserve_section_ids` is an optional set of section-ids (the
  second component of the ownership tag); sections whose section-id appears in the set
  survive the strip. Spec § Stage 7: terminal section-ids are always preserved; validation
  section-ids only when the caller's finalize policy keeps them (the operator approved without
  further validation and the section carries concerns). The caller assembles the
  set. Used at finalize so post-approve validation sections and pre-approve section-writer
  artefacts are removed, leaving only operator-authored prose and the review's journals.

  Args:
    body: Document body (no frontmatter).
    preserve_section_ids: The section-ids whose sections survive; `None` preserves none.

  Returns:
    `body` with owned H1 sections removed according to the policy.
  """
  preserve_section_ids = preserve_section_ids or set()
  spans = _enumerate_h1_spans(body)
  # guard: no H1 section at all — nothing to remove
  if not spans:
    return body
  keep_ranges: list[tuple[int, int]] = []
  if spans[0][0] > 0:
    keep_ranges.append((0, spans[0][0]))
  for start, end, _title, _heading in spans:
    section_text = body[start:end]
    heading_len = len(_heading_line_for(start, end, body))
    if _parser.is_journal_section(section_text[heading_len:]):
      keep_ranges.append((start, end))
      continue
    owner = _owner_of_section(section_text[heading_len:])

    # owner is (flat_name, section_id); preserve check is on section_id
    # per spec § Stage 7 (preserve-set keyed by section-id, since
    # section-id is unique across both umbrellas — see § review-class
    # configuration).
    # an owned section whose section-id is absent from the preserve-set is dropped from the trim
    if owner is not None and owner[1] not in preserve_section_ids:
      continue
    keep_ranges.append((start, end))
  return "".join(body[s:e] for s, e in keep_ranges)


def strip_sections_by_id(body: str, section_ids: set[str]) -> str:
  """
  Remove the owned H1 sections whose section id is in `section_ids`, keeping every other byte.

  Guarantees:
    - Only an H1 section whose first content line is a well-formed `#expert/<name>/<section-id>` tag with its section
      id in the set is removed, heading, tag and content together.
    - The review's journals, untagged sections, foreign tagged sections and every other byte stay as they are.

  Args:
    body: Document body (no frontmatter).
    section_ids: The section ids, the second part of an ownership tag, whose sections are removed.

  Returns:
    `body` without the matching owned sections; unchanged when none matches.
  """

  # Contract:
  # Only an H1 section whose first content line is a well-formed `#expert/<name>/<section-id>` tag with its section
  # id in the set is removed, heading, tag and content together; `# History`, untagged sections, foreign tagged
  # sections and every other byte stay as they are.

  # every owned section named in the set is dropped; the spans between and around them stay byte for byte
  keep_ranges: list[tuple[int, int]] = []
  cursor = 0
  for start, end, _title, _heading in _enumerate_h1_spans(body):
    owner = _owner_of_section(body[start:end][len(_heading_line_for(start, end, body)):])
    if owner is not None and owner[1] in section_ids:
      keep_ranges.append(( cursor, start ))
      cursor = end
  keep_ranges.append(( cursor, len(body) ))
  return "".join(body[s:e] for s, e in keep_ranges)


def strip_discussion(body: str) -> str:
  """
  Remove every discussion block of a report from `body`.

  A block is recognised by its tag, never by its heading, which is written in the document's language.

  Guarantees:
    - Every byte outside the removed blocks is kept as it was.
    - A tag inside a code fence never marks a block.

  Args:
    body: Document body (no frontmatter).

  Returns:
    `body` without any H1 section whose first non-empty line is the discussion-block tag; each block runs to the
    next H1 or the end of the body. A body with no such section comes back unchanged.
  """

  # Contract:
  # Every byte outside a removed discussion block MUST be kept as it was, and a tag inside a code fence MUST NOT
  # mark a block.

  # each block runs from its heading to the next H1 or the end; every other range is kept as it stands
  keep_ranges: list[tuple[int, int]] = []
  cursor = 0
  for start, end, _title, _heading in _enumerate_h1_spans(body):
    heading_len = len(_heading_line_for(start, end, body))

    # only a section the discussion tag opens is removed
    if _section_tag_line(body[start + heading_len:end]) != Tag.DISCUSSION:
      continue
    keep_ranges.append((cursor, start))
    cursor = end
  keep_ranges.append((cursor, len(body)))
  return "".join(body[s:e] for s, e in keep_ranges)


# The two operator-answered callout kinds a writer round folds: a tagged question and a
# decision-candidate (which carries no `#review/` tag by design — its type token is its identity).
_ANSWERED_QUESTION_BLOCK_RE = re.compile(
    r"(?ms)^>[ \t]*(?:\[!question\][^\n]*#review/question|\[!decision-candidate\])[^\n]*\n"
    r"(?:>[^\n]*\n)*?"
    r">[ \t]*-[ \t]*\[[xX]\][^\n]*\n"
    r"(?:>[^\n]*\n)*"
    r"\n?"
)

# A ticked option line of a quoted callout block.
_TICKED_LINE_RE = re.compile(r"(?m)^>[ \t]*-[ \t]*\[[xX]\]")


def strip_answered_questions(body: str) -> str:
  """
  Remove every answered operator callout — a ticked `#review/question` or a ticked
  `[!decision-candidate]` — from `body`.

  Guarantees:
    - A question or candidate callout carrying no ticked option survives untouched — it is
      still awaiting the operator — and so does a question carrying several ticked options, or a candidate with
      both its boxes ticked, which answer nothing.
    - A callout inside a code fence, and any line outside the callout's own `>` lines, survives
      untouched.
    - Only `[!question] #review/question` and `[!decision-candidate]` callouts are considered;
      a ticked option inside any other callout (a ticked `[!note] #review/other`
      callout, say) is left exactly as found.

  Args:
    body: Document body (no frontmatter).

  Returns:
    `body` with each answered block removed, together with the blank line that separated it
    from the next block.
  """

  # Contract:
  # A `[!question] #review/question` or `[!decision-candidate]` callout carrying a ticked
  # option MUST NOT survive this call, and a callout of any other kind — or one with no ticked
  # option, or one carrying several ticked options — MUST survive byte-for-byte.

  return _parser.sub_outside_fences(_ANSWERED_QUESTION_BLOCK_RE, _strip_if_answered, body)


def _strip_if_answered(match: re.Match[str]) -> str:
  """
  Decide what an answered-looking callout block is replaced with.

  Args:
    match: One match of the answered-callout pattern, a whole question or decision-candidate block.

  Returns:
    An empty string for an answered block; the block itself for a question with several ticked options or a
    candidate with both boxes ticked.
  """

  # guard: a question ticked more than once, or a candidate accepted and rejected at once, carries no answer and
  # stays open for the operator
  if len(_TICKED_LINE_RE.findall(match.group(0))) > 1:
    return match.group(0)
  return ""


# Inert H1 placeholder that stands in for a lifted `#protected/...` section while the
# body-wide finalize strips run. An untagged H1 owns its own span, so strip_owned_h1_sections
# keeps it (owner is None); no strip matches its text, so it round-trips byte-for-byte.
_PROTECTED_PLACEHOLDER = "# LAZY-REVIEW-PROTECTED-PLACEHOLDER-{idx}"


def protected_section_owner(section_body: str) -> str | None:
  """
  Name the owner a section's `#protected/<owner>/<region>` tag declares.

  Args:
    section_body: Section text below its H1 heading line.

  Returns:
    The `<owner>` part of the tag when the first non-empty line starts with the `#protected/` prefix, else `None`.
  """
  for line in section_body.split("\n"):
    stripped = line.strip()

    # leading blank lines are passed over so the protected tag is matched on the first line with content
    if not stripped:
      continue

    # guard: a first content line without the prefix leaves the section unprotected
    if not stripped.startswith(Tag.PROTECTED_PREFIX):
      return None
    return stripped[len(Tag.PROTECTED_PREFIX):].split("/", 1)[0]
  return None


def _is_section_protected(section_body: str) -> bool:
  """
  Report whether the section's first non-empty content line is a `#protected/` owner tag.

  Args:
    section_body: Section text below its H1 heading line.

  Returns:
    True when the first non-empty line starts with the `#protected/` prefix, False otherwise.
  """
  return protected_section_owner(section_body) is not None


def split_out_protected_sections(body: str) -> tuple[str, list[str]]:
  """
  Replace every `#protected/<owner>/...` H1 section with an inert placeholder H1.

  A protected section is foreign-owned by another plugin (e.g. the wiki's `# See also`
  block) and must survive finalize byte-for-byte, including any HTML markers inside it that
  the body-wide `strip_markers` pass would otherwise eat. Lifting each such section out to a
  placeholder before those passes, then restoring it afterwards (see
  :func:`restore_protected_sections`), keeps the section intact while the passes still clean
  the rest of the body.

  Args:
    body: Document body (without frontmatter) to scan for protected sections.

  Returns:
    A tuple of the body with each protected section replaced by a placeholder H1 line, and
    the ordered list of original section texts (list index = placeholder index).
  """
  spans = _enumerate_h1_spans(body)

  # guard: no H1 sections — nothing protected to lift
  if not spans:
    return body, []
  out: list[str] = []
  saved: list[str] = []
  cursor = 0
  for start, end, _title, _heading in spans:
    section_text = body[start:end]
    heading_len = len(_heading_line_for(start, end, body))

    # only protected sections are lifted; every other section is left for the normal passes
    if not _is_section_protected(section_text[heading_len:]):
      continue
    out.append(body[cursor:start])
    out.append(_PROTECTED_PLACEHOLDER.format(idx=len(saved)) + "\n")
    saved.append(section_text)
    cursor = end
  out.append(body[cursor:])
  return "".join(out), saved


def restore_protected_sections(body: str, saved: list[str]) -> str:
  """
  Swap each placeholder H1 back to its original `#protected/...` section text.

  Inverse of :func:`split_out_protected_sections`: the placeholder lines are inert through
  every finalize pass, so each is still present and is replaced verbatim by the section it
  stood in for.

  Guarantees:
    - Given the exact `(body, saved)` pair `split_out_protected_sections` produced, every
      protected section's original text is reproduced byte-for-byte, in its original
      position.

  Args:
    body: Body carrying the placeholder H1 lines produced by `split_out_protected_sections`.
    saved: The ordered original section texts (list index = placeholder index).

  Returns:
    The body with every placeholder restored to its original protected section.
  """

  # Contract:
  # Given the exact `(body, saved)` pair `split_out_protected_sections` produced, this MUST
  # reproduce each protected section's original text byte-for-byte, in its original position.

  for idx, section_text in enumerate(saved):
    body = body.replace(_PROTECTED_PLACEHOLDER.format(idx=idx) + "\n", section_text, 1)
  return body


def fold_edit_markers(body: str, *, style: str) -> str:
  """
  Fold every edit-annotation marker in a document body into its final text.

  Text outside the markers passes through unchanged except for blank-line normalisation: every run of three or more
  newlines outside code fences collapses, whether or not the body carries any marker, so normalisation alone can
  change the result. Sections owned by other plugins are left out of the fold and of that normalisation.

  Guarantees:
    - Every foreign `#protected/<owner>/...` H1 section, such as the wiki See-also block or the review `# History`
      section, is reproduced byte-for-byte, including any markup inside it.

  Args:
    body: Document body, without frontmatter.
    style: Name of the edit-marker style the markers are written in.

  Returns:
    The body with all markers of `style` folded and the protected sections intact.

  Raises:
    ValueError: If `style` is not a known edit-marker style.
  """

  # Contract:
  # Every foreign `#protected/<owner>/...` H1 section MUST come out byte-for-byte identical to how it went in,
  # including any markup inside it, whatever markers the rest of the body carries.

  # lift foreign `#protected/<owner>/...` sections so the fold never reaches inside them
  rest, saved = split_out_protected_sections(body)

  # fold every edit marker of the pinned style in what remains, then splice the sections back
  return restore_protected_sections(_edit_markup.strip_markers(rest, style = style), saved)


def _apply_frontmatter_overlay(
    frontmatter_text: str,
    overlay: Mapping[str, object],
) -> str:
  """
  Write every key of `overlay` into `frontmatter_text` as given.

  Args:
    frontmatter_text: Frontmatter text, fences included.
    overlay: Keys and values to write into the frontmatter.

  Returns:
    The updated frontmatter text with all overlay keys written in.
  """
  full = frontmatter_text  # already contains fences
  for key, value in overlay.items():
    full = _fm.set_field(full, key, value)
  return full


def _strip_owned_meta_and_history(body: str) -> str:
  """
  Remove the banner, all owned sections, and the review's journals from `body`.

  Args:
    body: Document body (no frontmatter).

  Returns:
    `body` stripped of banner, approve-checkbox lines, owned H1 sections, and the review's journals.
  """
  body = _strip_banner(body)
  body = _parser.sub_outside_fences(_APPROVE_LINE_RE, "", body)
  return _drop_sections(body, drop_owned=True, drop_history=True)


def reassemble(
    *,
    operator_text: str,
    agent_body: str,
    phase: str,
    agent_frontmatter_overlay: Mapping[str, object],
    owned_owner: tuple[str, str] | None = None,
    section_layout: dict[tuple[str, str], str] | None = None,
) -> str:
  """
  Splice the agent's reply onto the operator state per phase rules.

  `phase` is one of `'main'` or `'section'` — the pipeline category of the
  writer. It is NOT the section-group label (`'routing'` etc.); that is a separate concept
  owned by the routing configuration. `owned_owner` is the `(flat_name, section_id)`
  pair required when `phase='section'`. `section_layout` is an optional map of
  `(flat_name, section_id)` to `"top"` or `"bottom"`: top-positioned sections are placed
  before the operator's free body; bottom-positioned (and unmapped) sections are placed
  after it, before the review's journals.

  Guarantees:
    - For `phase='main'`, the returned body's content comes from `agent_body`; the
      operator's owned sections, `# History`, and banner are carried over unchanged.
    - For `phase='section'`, the returned body equals the operator's document except that
      `owned_owner`'s own section is replaced by the matching section from `agent_body`;
      any other edit the agent made is discarded.
    - For `phase='section'`, every untagged H1 section following the owned heading in the reply,
      up to the next tagged section or a heading the operator's document already carries, stays
      inside the owned section with its heading demoted to H2.

  Args:
    operator_text: The operator's full document text, frontmatter included.
    agent_body: The body the writer replied with.
    phase: The pipeline category of the writer, `'main'` or `'section'`.
    agent_frontmatter_overlay: The frontmatter keys the writer's reply asks to apply.
    owned_owner: The `(flat_name, section_id)` pair of the section writer; `None` for a main writer.
    section_layout: The position of each owner's section; an owner absent from it goes to the bottom.

  Returns:
    The reassembled document text with the agent's contribution grafted onto the operator
    state per the phase rules.

  Raises:
    ValueError: If `phase` is neither `'main'` nor `'section'`.
    ValueError: If `phase` is `'section'` and `owned_owner` is not given.
  """

  # Contract:
  # For phase='main', the returned document's body content MUST come from `agent_body`;
  # the operator's owned sections, `# History`, and banner MUST be restored unchanged. For
  # phase='section', the returned document MUST equal the operator's document except that
  # `owned_owner`'s own section is replaced by `agent_body`'s matching section; any other
  # edit in `agent_body` MUST be discarded.

  # Contract:
  # For phase='section', every untagged H1 section that follows the owned heading in the
  # reply, up to the next tagged section or a heading the operator's document already
  # carries, MUST stay inside the owned section with its heading demoted to H2.

  # Domain(review.dispatch):
  # # Ownership isolation between writer roles
  # Every review document splits into content the operator authored and sections other roles
  # own. When a round belongs to the main writer, only that content half returns to the
  # document; any section the writer touched, invented, or removed in its reply is discarded,
  # and the operator's owned sections and history are restored around the agreed content. When
  # a round belongs to a section writer, the reverse holds: the operator's whole document is
  # authoritative and only the writer's own owned section is taken from the reply — any edit
  # made anywhere else in the response is silently ignored. A writer's reach into the document
  # is bounded by its role, never by trust in what it chose to send back.

  _op_meta, op_body = _fm.parse(operator_text)
  op_fm_text = operator_text[: len(operator_text) - len(op_body)]

  # the operator's frontmatter is the base; the overlay, as passed, is written on top of it
  new_fm_text = _apply_frontmatter_overlay(op_fm_text, agent_frontmatter_overlay)

  # the phase decides which half of the document the agent was allowed to touch
  if phase == Phase.MAIN:
    return _reassemble_main(op_body, agent_body, new_fm_text, section_layout=section_layout)
  if phase == Phase.SECTION:
    # guard: section-phase reassembly is meaningless without an owner to target; reject the malformed call.
    if owned_owner is None:
      raise ValueError("reassemble(phase='section') requires owned_owner")
    return _reassemble_section(
        op_body, agent_body, new_fm_text, owned_owner, section_layout=section_layout,
    )
  raise ValueError(f"unknown reassemble phase: {phase!r}")


# ---------------------------------------------------- per-role reassemble


def _restore_owned_and_history(
    operator_body: str,
    new_content_body: str,
    *,
    skip_owner: tuple[str, str] | None = None,
    section_layout: dict[tuple[str, str], str] | None = None,
) -> str:
  """
  Append all operator-side owned sections and the review's journals onto `new_content_body`.

  The journals always close the document: `# History` first, `# Review log` last. When `section_layout` is
  provided, owned sections are split into two groups by position: `"top"` sections are prepended to
  `new_content_body` (between the status callout or banner and the operator's free body);
  `"bottom"` sections are appended after it, before the journals. When `section_layout` is
  `None` or a given owner is absent from the map, the section defaults to `"bottom"`.
  Operator-side duplicates of the same tagged section (identical tag line) are collapsed to
  the first instance — the tag pair is the section's identity, so a repeated instance is
  damage from an earlier round, not content.

  Args:
    operator_body: The operator's body, the source of the owned sections and the journals.
    new_content_body: The free content the sections are placed around.
    skip_owner: The `(flat_name, section_id)` pair whose section is left out; `None` leaves none out.
    section_layout: The position of each owner's section.

  Returns:
    The assembled body with top-positioned sections, `new_content_body`, bottom-positioned
    sections, and the journals joined in order.
  """
  top_parts: list[str] = []
  bottom_parts: list[str] = []
  spans = _enumerate_h1_spans(operator_body)
  journals: list[tuple[bool, str]] = []
  seen_tags: set[str] = set()
  for start, end, _title, _heading in spans:
    section_text = operator_body[start:end]
    heading_len = len(_heading_line_for(start, end, operator_body))
    section_body_only = section_text[heading_len:]
    owner = _owner_of_section(section_body_only)
    tagged = _is_foreign_section(section_body_only)
    if _parser.is_journal_section(section_body_only):
      journals.append(( _parser.is_log_section(section_body_only), section_text ))
      continue

    # spec inv 8: preserve every foreign tagged H1 section (any tag prefix, not only the 2-part
    # #expert/<flat>/<section-id>), since downstream overlays may carry other prefixes; a report's
    # discussion block is tagged but is the main writer's own content, so it is not preserved here.
    # only foreign-owned tagged sections get re-placed; untagged main-writer body and the
    # caller's own section are passed over — but an ownerless tagged section (owner is None) never matches a None
    # skip_owner.
    if not tagged or (skip_owner is not None and owner == skip_owner):
      continue
    tag_line = _section_tag_line(section_body_only)

    # the tag pair is the section's identity — a second operator-side instance with the same
    # tag is a duplicate; restore only the first so damaged documents self-heal to one instance.
    if tag_line is not None and tag_line in seen_tags:
      continue
    if tag_line is not None:
      seen_tags.add(tag_line)
    position = (section_layout or {}).get(owner, Position.BOTTOM) if owner else Position.BOTTOM
    if position == Position.TOP:
      top_parts.append(section_text)
    else:
      bottom_parts.append(section_text)
  parts: list[str] = []
  for chunk in top_parts:
    if not parts:
      parts.append(chunk)
    else:
      parts.append(_ensure_leading_blank(parts[-1], chunk))
  if parts:
    parts.append(_ensure_leading_blank(parts[-1], new_content_body))
  else:
    parts.append(new_content_body)
  for chunk in bottom_parts:
    parts.append(_ensure_leading_blank(parts[-1], chunk))

  # the kept history comes first, the review log closes the document
  for _is_log, journal in sorted(journals, key = lambda entry: entry[0]):
    parts.append(_ensure_leading_blank(parts[-1], journal))
  return "".join(parts)


def _ensure_leading_blank(prev_chunk: str, next_chunk: str) -> str:
  """
  Return `next_chunk` with a blank-line separator prepended when `prev_chunk` does not
  already end with one.

  Returns:
    `next_chunk` unchanged when `prev_chunk` ends with a blank line or is empty; otherwise
    `next_chunk` prefixed with the necessary newlines to produce one blank line of separation.
  """
  if prev_chunk.endswith("\n\n") or prev_chunk == "":
    return next_chunk
  if prev_chunk.endswith("\n"):
    return "\n" + next_chunk
  return "\n\n" + next_chunk


def _carry_banner_from_operator(operator_body: str, new_body: str) -> str:
  """
  Restore the operator's top banner above `new_body`'s first H1.

  The banner is repainted separately; this function preserves whatever banner was already
  in place so the body is never left banner-less in between. Normalizes trailing blank lines
  to exactly one blank line between the banner and the following content, preventing layout
  drift across rounds (Bug 30 part a).

  Returns:
    `new_body` with the operator's banner prepended and normalized, or `new_body` unchanged
    when the operator body carries no banner.
  """
  # guard: no banner block at the very top of operator_body — nothing to carry
  if (match := _BANNER_BLOCK_RE.match(operator_body)) is None:
    return new_body

  # normalize: strip all trailing newlines, then re-attach exactly one
  # trailing newline + one blank-line separator.
  head = match.group(0).rstrip("\n") + "\n\n"

  # strip any banner already in new_body to avoid duplication.
  new_body_no_banner = _strip_banner(new_body).lstrip("\n")
  return head + new_body_no_banner


def _document_title_heading(body: str) -> str | None:
  """
  Return the heading line of the document's title.

  The title is the first H1 that is neither one of the review's journals nor any tagged section — that is,
  the document headline the operator authored. Returns None when the body carries no such H1.

  Args:
    body: Document body (post-frontmatter) to inspect.

  Returns:
    The title heading line without its trailing newline, or None.
  """
  spans = _enumerate_h1_spans(body)
  for start, end, _title, _heading in spans:
    section_text = body[start:end]
    heading_line = _heading_line_for(start, end, body)
    section_body_only = section_text[len(heading_line):]

    # a journal of the review is not the title
    if _parser.is_journal_section(section_body_only):
      continue

    # tagged sections (expert-owned, protected, consumer overlays) are not the title
    if _is_section_tagged(section_body_only):
      continue
    return heading_line.rstrip("\n")
  return None


def _carry_title_from_operator(operator_body: str, new_content: str) -> str:
  """
  Restore the document title onto `new_content` when the main writer dropped it.

  The title H1 is the document's identity, not writer-editable content, so a writer that omits it does not delete
  it from the document. Nothing changes when the writer kept a title H1 or when the operator body has none.

  Args:
    operator_body: The operator-anchored base the writer edited from.
    new_content: The writer's content body, owned sections and history already stripped.

  Returns:
    `new_content` with the operator's title re-anchored at the top when the writer dropped it, otherwise
    `new_content` unchanged.
  """

  # Domain(review.markup):
  # # The document title is not writer-editable content
  # The first untagged, unowned heading in a document is its title — the operator's own
  # headline, not something any writer role may silently remove. A main writer's reply that
  # drops it is not treated as an intentional deletion; the title is re-anchored at the top
  # of whatever content the writer returned, because losing it would leave nothing for the
  # document's other placement rules to anchor against.

  op_title = _document_title_heading(operator_body)

  # guard: operator body carries no title H1 — nothing to restore
  if op_title is None:
    return new_content

  # a writer that kept a title H1 needs nothing restored, so its content stays untouched
  if _document_title_heading(new_content) is not None:
    return new_content
  return op_title + "\n\n" + new_content.lstrip("\n")


def _extract_writer_section(
    agent_body: str, owner: tuple[str, str], operator_body: str,
) -> str | None:
  """
  Extract `owner`'s section from a section writer's reply, keeping the writer's own inner H1s.

  Args:
    agent_body: The section writer's reply body.
    owner: The `(flat_name, section_id)` pair of the writer's owned section.
    operator_body: The operator's current body, whose headings mark echoed operator sections.

  Returns:
    The owned section text, or `None` when the reply carries no section owned by `owner`. Every
    untagged H1 section after the owned heading, up to the next tagged section or a heading the
    operator's document already carries, stays inside it with its heading demoted to H2.
  """

  # Domain(review.dispatch):
  # # A section writer's headings belong to its section
  # A section writer owns exactly one top-level section, so any top-level heading it writes
  # below its own is a subdivision of that section, not a new section of the document. It is
  # kept, one level lower, inside the owned section. A heading the operator's document already
  # carries, or a heading carrying another owner's tag, marks where the writer's section ends:
  # anything from there on is an echo of the rest of the document and stays discarded.

  spans = _enumerate_h1_spans(agent_body)
  op_headings = {heading for _start, _end, _title, heading in _enumerate_h1_spans(operator_body)}
  for idx, (start, end, _title, _heading) in enumerate(spans):
    heading_len = len(_heading_line_for(start, end, agent_body))

    # only the owned section starts the extraction
    if _owner_of_section(agent_body[start + heading_len:end]) != owner:
      continue
    parts = [agent_body[start:end]]
    for next_start, next_end, _next_title, next_heading in spans[idx + 1:]:
      next_heading_len = len(_heading_line_for(next_start, next_end, agent_body))

      # a tagged section or an echoed operator heading ends the writer's section
      if _is_section_tagged(agent_body[next_start + next_heading_len:next_end]) or next_heading in op_headings:
        break
      parts.append("#" + agent_body[next_start:next_end])
    return "".join(parts)
  return None


def _reassemble_main(
    operator_body: str,
    agent_body: str,
    new_fm_text: str,
    *,
    section_layout: dict[tuple[str, str], str] | None = None,
) -> str:
  """
  Reassemble a main-writer round: agent content is authoritative, operator scaffolding is
  restored.

  Returns:
    The reassembled document text with the new frontmatter, agent content body, restored
    operator owned sections and history, and the operator's banner.
  """
  # 1. Agent's content body is authoritative for user content.
  new_content = _strip_owned_meta_and_history(agent_body)

  # 1b. Restore the document title if the writer dropped it (Bug 105).
  new_content = _carry_title_from_operator(operator_body, new_content)

  # 2. Restore operator's owned sections + history.
  rebuilt = _restore_owned_and_history(operator_body, new_content, section_layout=section_layout)

  # 3. Restore the operator's banner anchor; the banner itself is repainted separately.
  rebuilt = _carry_banner_from_operator(operator_body, rebuilt)
  return new_fm_text + rebuilt


def _reassemble_section(
    operator_body: str,
    agent_body: str,
    new_fm_text: str,
    owned_owner: tuple[str, str],
    *,
    section_layout: dict[tuple[str, str], str] | None = None,
) -> str:
  """
  Reassemble a section-writer round around the operator's body.

  The operator's body is authoritative; only the agent's owned section is taken from the agent reply.

  Args:
    operator_body: The operator's body, without frontmatter.
    agent_body: The body the writer replied with.
    new_fm_text: The frontmatter block of the reassembled document.
    owned_owner: The `(flat_name, section_id)` pair of the section writer.
    section_layout: The position of each owner's section; an owner absent from it goes to the bottom.

  Returns:
    The reassembled document text with the new frontmatter, operator body with the agent's
    owned section spliced in at the configured position, and the operator's banner restored.
  """
  # body comes from operator — agent's body edits are IGNORED.
  # Pull only the agent's owned section.
  agent_owned = _extract_writer_section(agent_body, owned_owner, operator_body)

  # operator body minus owned sections AND journals — we re-add both
  # below in canonical order (owned first, journals last). Bug 30.
  op_body_no_owned = _drop_sections(
      operator_body,
      drop_owned=True,
      drop_history=True,
  )

  # splice the agent's owned section in BEFORE History so the History
  # terminal invariant holds. Position is taken from `section_layout`
  # — `"top"` prepends the section above the operator's free body,
  # `"bottom"` (or unmapped) appends it below. Without this lookup
  # the agent's NEW section always lands at the end of the content
  # body, ignoring its `position` configuration (Bug 67); the layout
  # mechanism in `_restore_owned_and_history` only sees operator-side
  # owned sections, not the agent's fresh one we're splicing in here.
  if agent_owned is not None:
    position = (section_layout or {}).get(owned_owner, Position.BOTTOM)
    if position == Position.TOP:
      if op_body_no_owned:
        op_body_no_owned = agent_owned + _ensure_leading_blank(
            agent_owned, op_body_no_owned,
        )
      else:
        op_body_no_owned = agent_owned
    else:
      op_body_no_owned = op_body_no_owned + _ensure_leading_blank(
          op_body_no_owned, agent_owned,
      )
  rebuilt = _restore_owned_and_history(
      operator_body, op_body_no_owned, skip_owner=owned_owner, section_layout=section_layout,
  )
  return new_fm_text + _carry_banner_from_operator(operator_body, rebuilt)


