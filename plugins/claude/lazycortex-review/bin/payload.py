"""Build agent requests and validate agent responses.

Together with :mod:`body` and :mod:`reapply`, this module enforces the
ownership-isolation contract: an agent response is applied only after
it passed validation, and validation refuses responses that overstep
the role's mandate.

Request shape (matches the trimmed protocol contract in
`references/lazy-review.doc-review-protocol.md`):

    {
      "role":   "<free-form string from expert config>",
      "round":  N,
      "source": [{"path": "source/<file>"} | {"path": "<repo-relative path>", "root": "repo"}],
      "context": [{"path": "<repo-relative path>", "root": "repo"}, ..., {"path": "context/<file>"}, ...],
                  # an entry without `root` is relative to the job directory; `root: repo` is read in place
                  # from the expert's working directory
      "result": [{"path": "result/<file>"}],
      "edit_marker_style": "simple | diff | criticmarkup | html",
      "decisions": ["<repo-relative path>", ...],
                  # writer modes only; the decisions registries, read from the working tree
      "guidelines": ["<absolute or repo-relative path>", ...],
                  # writer modes only; the guideline files of the role, which core cuts into pieces when it queues
                  # the job: the queued request keeps only a file that could not be cut
      "owned_section": "<H1 title>"   # section-writer only
    }

The request carries `edit_marker_style` only; the rules for that style come from the core parts
`lazy-core.markdown-edit-markers` and `lazy-core.markdown-edit-markers-<style>`, attached to a main-writer job.

Response shape:

    {
      "outcome":       "edited | empty | noop | error",
      "result":        [{"path": "result/<document>"}, {"path": "result/<attachment>"}, ...],
      "history_entry": "<one-sentence summary>",
      "history_removed": ["<what the edit turned down or took out, and why>", ...],
      "error":         {"category": "...", "message": "..."}
    }

For `outcome=edited` the FIRST entry of `result` is the job's own result document — main
writers write the full document body, section writers write only the markdown body of
their owned section (no H1 heading, no ownership tag — the dispatcher emits both itself).
Every FURTHER entry is an attachment the collector puts beside the landed document under
the entry's own basename; only `mode=main` may carry them. The output transport is
unified; `response.json` carries only metadata.
"""
from __future__ import annotations

import os
import unicodedata
from dataclasses import dataclass

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from errors import PayloadError  # pylint: disable=import-error
# waiver: `import parser` is the local sibling parser.py, not the removed stdlib `parser` module
import parser as _parser  # pylint: disable=import-error,deprecated-module
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from keys import JobKey, Outcome, Phase, Tag  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from typing import Final

  from collections.abc import Iterable, Mapping


@dataclass(frozen=True)
class OwnershipViolationInfo:
  """
  Diagnostic record produced when a section-writer touches content outside its owned section.

  Not an exception — the reapply pipeline applies the graceful-clipped result and surfaces this
  info alongside so the dispatcher can log it, raise a UX warning, or quarantine the misbehaving
  expert without discarding the agent's owned-section work.

  Attributes:
    expert: Flat name of the expert whose section-write was flagged.
    message: Human-readable description of the ownership violation.
  """
  expert: str
  message: str


# Per-kind valid outcomes (spec table in protocol doc).
_OUTCOMES_BY_KIND: dict[str, set[str]] = {
    "review":   {"edited", "empty", "error"},
    "repair":   {"edited", "error"},
    "history":  {"summarized", "noop", "error"},
}

# Outcomes that require `result` in the response.
_OUTCOMES_REQUIRING_RESULT = {"edited"}
# Outcomes that require `history_entry` in the response.
_OUTCOMES_REQUIRING_HISTORY_ENTRY = {"edited", "summarized"}

# ------------------------------------------------------------ build_request


_VALID_MODES = frozenset({"main", "validation", "terminal", "history", "repair"})

# The `root` value of a request entry whose path is repo-relative and read in place from the expert's working
# directory; an entry without `root` is relative to the job directory.
ROOT_REPO: Final = "repo"


def _entry(path: str, *, in_repo: bool) -> dict[str, str]:
  """
  Build one source or context entry of a request.

  Args:
    path: The entry's path.
    in_repo: Whether the path is repo-relative and read in place rather than relative to the job directory.

  Returns:
    The entry, carrying the repository root mark when the path is repo-relative.
  """
  # a job file is named by its path alone; a repository file also says where its path starts
  return { JobKey.PATH: path, JobKey.ROOT: ROOT_REPO } if in_repo else { JobKey.PATH: path }


def build_request(
    *,
    kind: str,
    mode: str,
    role: str,
    round_: int,
    source_path: str,
    context_paths: Iterable[str],
    result_path: str,
    edit_marker_style: str,
    concerns: list[dict] | None = None,
    source_in_repo: bool = False,
    repo_context_paths: Iterable[str] = (),
) -> dict:
  """
  Build the agent request envelope.

  `mode` is the structural classification of the dispatch — one of
  `main` / `validation` / `terminal` / `history` / `repair`
  — derived from the expert's bucket in config. The dispatcher
  enforces ownership / IO contract by mode; the protocol's per-mode
  rules describe what is wire-true (where output goes, what the
  dispatcher strips on reapply).

  `role` is a free-form string from the expert's config — the agent
  consumes it via `request.json.role` and decides how to branch
  (or whether to branch at all). The dispatcher transports it
  verbatim and does NOT enforce semantics. Two experts sharing a
  bucket (and therefore a mode) may carry different roles.

  Args:
    kind: Dispatch kind (`review`, `repair`, or `history`); used for validation only, not written to wire.
    mode: Structural classification of the dispatch (`main`, `validation`, `terminal`, `history`, or `repair`).
    role: Free-form role string from the expert's config, transported verbatim.
    round_: Current round number.
    source_path: Path to the source file, or empty string to omit the field.
    context_paths: Job-relative paths of the context files that exist in no repository file.
    result_path: Path to the result file, or empty string to omit the field.
    edit_marker_style: Edit marker style identifier (`simple`, `diff`, `criticmarkup`, or `html`).
    concerns: Optional list of `{group, writer, section_h1_title, content}` entries describing
      currently-non-empty validation H1 sections. Omitted from the request when `None` or empty.
    source_in_repo: Whether `source_path` is repo-relative and read in place, rather than relative to the job
      directory.
    repo_context_paths: Repo-relative paths of the context files the expert reads in place; their entries come
      before those of `context_paths`.

  Returns:
    Request envelope dict ready to serialize as `request.json`.

  Raises:
    PayloadError: If `kind` is not a recognized dispatch kind or `mode` is not a valid mode.
  """
  # guard: an unknown dispatch kind has no outcome set to build a request against
  if kind not in _OUTCOMES_BY_KIND:
    raise PayloadError(f"unknown kind: {kind!r}")
  # guard: an unknown mode would hand the agent an instruction it cannot follow
  if mode not in _VALID_MODES:
    raise PayloadError(
        f"unknown mode: {mode!r}; allowed: {sorted(_VALID_MODES)}"
    )

  # `kind` is not written to the request: it only gates the build against
  # `_OUTCOMES_BY_KIND` above and is passed to validate_response by the caller.
  request: dict = {
      JobKey.MODE: mode,
      JobKey.ROLE: role,
      JobKey.ROUND: round_,
      JobKey.EDIT_MARKER_STYLE: edit_marker_style,
      JobKey.SOURCE: [ _entry(source_path, in_repo = source_in_repo) ] if source_path else [],
      JobKey.CONTEXT: [
          *( _entry(path, in_repo = True) for path in repo_context_paths ),
          *( _entry(path, in_repo = False) for path in context_paths ),
      ],
      JobKey.RESULT: [{JobKey.PATH: result_path}] if result_path else [],
  }
  if concerns:
    request[Outcome.CONCERNS] = concerns
  return request


# An attachment entry's only legal prefix: the job's own result directory.
_RESULT_PREFIX = "result/"

# The code points that bound the control characters an attachment's file name may not carry: every one below
# the first printable character, and the delete character.
_FIRST_PRINTABLE = 32
_DELETE = 127

# The Unicode normalisation form an attachment's file name must already be in: the composed one.
_COMPOSED: Final = "NFC"


def attachment_basename(entry: object) -> str:
  """
  Resolve one attachment entry of a response's `result` array to its bare filename.

  Guarantees:
    - A returned name is a plain file name: it is never empty and carries no path separator, no parent hop and no
      control character. It is always in composed (`NFC`) spelling, the spelling git reports paths in, so the name
      checked against git and the name written are the same name; an entry whose name is in any other spelling
      raises `PayloadError`. A name that cannot be encoded as a file name (a lone surrogate) raises `PayloadError`
      too.

  Args:
    entry: One `result` array member: an object `{"path": "result/<file>"}`; an entry that is not an object is
      read as its path.

  Returns:
    The attachment's basename, the name it takes beside the landed document.

  Raises:
    PayloadError: If the entry names no path string, points outside the job's own `result/`,
      resolves to anything but a plain filename, carries a control character in the name, names a file
      whose name is not in composed (`NFC`) spelling, or names a file whose name cannot be encoded as a file
      name (a lone surrogate).
  """

  # Domain(review.dispatch):
  # # An attachment names a neighbour, never a location
  # What an expert declares as an attachment is only ever a file NAME: where the file ends up
  # is the collector's decision, taken from where the document lands, never the expert's. An
  # entry that carries any location of its own — a directory, a parent hop, a path outside the
  # job's own output directory — is claiming a placement it has no standing to claim, so it is
  # read as a malformed response rather than honoured, and the whole landing is refused.

  # Contract:
  # A returned name is a plain file name: it is NEVER empty and carries no path separator, no parent hop and no
  # control character (a code point below 32, or 127). It is always in composed (`NFC`) spelling, the spelling git
  # reports paths in, so the name checked against git and the name written are the same name. It is always a name
  # the file system can be handed: one that cannot be encoded as a file name (a lone surrogate) is refused. An entry
  # that would yield anything else raises `PayloadError`.

  path = entry.get(JobKey.PATH) if isinstance(entry, dict) else entry

  # guard: an entry that resolves to anything but a path string names no file
  if not isinstance(path, str):
    raise PayloadError(f"attachment entry carries no path: {entry!r}")

  # guard: an attachment lives under the job's own result/ dir and nowhere else
  if not path.startswith(_RESULT_PREFIX):
    raise PayloadError(f"attachment path outside result/: {path!r}")
  name = path[len(_RESULT_PREFIX):]

  # guard: the basename is a plain filename — no separator, no parent hop, never empty
  if not name or "/" in name or "\\" in name or name in {".", ".."}:
    raise PayloadError(f"attachment basename is not a plain filename: {path!r}")

  # guard: a control character is never part of a file's name here — a NUL cannot be handed to any program
  # at all, and the others corrupt every line that names the file
  if any(ord(char) < _FIRST_PRINTABLE or ord(char) == _DELETE for char in name):
    raise PayloadError(f"attachment basename carries a control character: {path!r}")

  # guard: a name is taken only in its composed spelling — the one git reports paths in — so the name that is
  # checked against git and the name that is written are the same name
  if unicodedata.normalize(_COMPOSED, name) != name:
    raise PayloadError(f"attachment basename is not in composed (NFC) spelling: {path!r}")

  # guard: a name the file system cannot be handed (a lone surrogate) can neither be asked about nor written
  try:
    os.fsencode(name)
  except UnicodeEncodeError as error:
    raise PayloadError(f"attachment basename cannot be encoded as a file name: {path!r}") from error
  return name


# ------------------------------------------------------- validate_response


def validate_response(response: Mapping, *, kind: str) -> None:
  """
  Raise `PayloadError` if `response` violates the per-kind contract.

  `role` is no longer an input — every writer returns body content via `result: [{"path": "result/<file>"}]` under
  the unified transport, so the validator does not need to know which role the response came from.

  Args:
    response: Parsed response mapping from the agent's `response.json`.
    kind: Dispatch kind (`review`, `repair`, or `history`) that governs which outcomes are valid.

  Raises:
    PayloadError: If `outcome` is missing, not valid for the given `kind`, or required fields
      (`result`, `history_entry`) are absent or empty.
  """

  # Domain(review.dispatch):
  # # Outcome vocabulary is scoped to the dispatch kind
  # What a writer may legitimately claim happened depends on what kind of work it was asked to
  # do. An ordinary review round may report an edit, a deliberate no-change, or a failure; a
  # repair round may only report a fix or a failure, since repair work has no legitimate
  # "nothing to change" outcome; and a history round may report a summary, a metadata-only
  # no-change, or a failure. An outcome outside its kind's own set is not a valid claim,
  # whatever the outcome token itself means in another kind's context.

  outcome = response.get(JobKey.OUTCOME)
  # guard: a response without a string outcome cannot be checked against any kind
  if not isinstance(outcome, str):
    raise PayloadError("response missing 'outcome' (must be a string)")
  valid = _OUTCOMES_BY_KIND.get(kind)

  # Special tolerance: kind=history may legitimately return either
  # 'noop' or 'summarized'; 'summarized' is the in-spec name, 'noop'
  # is the metadata-only signal.
  if kind == Phase.HISTORY and outcome == Outcome.NOOP:
    return
  # guard: an unknown kind has no outcome set to validate against
  if valid is None:
    raise PayloadError(f"unknown kind: {kind!r}")
  # guard: an outcome outside the kind's own set is not a valid claim
  if outcome not in valid:
    raise PayloadError(
        f"outcome={outcome!r} not valid for kind={kind!r}; "
        f"allowed: {sorted(valid)}"
    )
  if outcome in _OUTCOMES_REQUIRING_RESULT:
    # Unified output transport: every writer (main / section /
    # repair) returns `result: [{"path": "result/<file>"}]`. Main writers write the
    # full document body; section writers write only the section
    # body (no H1 heading, no ownership tag — the dispatcher emits
    # both itself).
    result = response.get(JobKey.RESULT)
    if not isinstance(result, list) or not result:
      raise PayloadError(
          f"outcome={outcome!r} requires non-empty 'result' array"
      )
  if outcome in _OUTCOMES_REQUIRING_HISTORY_ENTRY and kind != Outcome.REPAIR:
    entry = response.get(JobKey.HISTORY_ENTRY)
    if not isinstance(entry, str) or not entry.strip():
      raise PayloadError(
          f"outcome={outcome!r} on kind={kind!r} requires non-empty 'history_entry'"
      )


# ------------------------------------------- section-writer body guard




def _strip_owned_section(body: str, owned_expert: str) -> str:
  """
  Remove the H1 section owned by `owned_expert` so the remaining text can be compared against
  the operator's same-stripped body.

  Args:
    body: Full document body text to strip from.
    owned_expert: Flat expert name identifying the section to remove.

  Returns:
    Document body with the owned section removed; all other sections are preserved verbatim.
  """
  headings = _parser.find_all_h1_headings(body)
  keep_ranges: list[tuple[int, int]] = []
  # guard: a body with no H1 heading holds no owned section to strip
  if not headings:
    return body
  if headings[0][0] > 0:
    keep_ranges.append((0, headings[0][0]))
  for i, (start, match_end, _title) in enumerate(headings):
    end = headings[i + 1][0] if i + 1 < len(headings) else len(body)
    section = body[start:end]
    line_end = body.find("\n", match_end)
    heading_len = (line_end + 1 - start) if line_end != -1 else (end - start)
    rest = section[heading_len:]

    # First non-empty line under heading.
    # Extract the flat name (first component of the tag) to compare
    # against owned_expert. Tag format is #expert/<flat>/<section_id>
    # — take only the first /-delimited component.
    owner_flat = None
    for raw in rest.splitlines():
      stripped = raw.strip()

      # leading blank lines are passed over so the owner tag is read from the first line with content
      if not stripped:
        continue
      if stripped.startswith(Tag.EXPERT_PREFIX):
        rest_tag = stripped[len(Tag.EXPERT_PREFIX):].strip()
        owner_flat = rest_tag.split("/")[0]
      break

    # the owned section is the one being stripped, so it stays out of the kept ranges
    if owner_flat == owned_expert:
      continue
    keep_ranges.append((start, end))
  return "".join(body[s:e] for s, e in keep_ranges)


def check_section_writer_response(
    *,
    operator_body: str,
    agent_body: str,
    owned_expert: str,
) -> OwnershipViolationInfo | None:
  """
  Detect whether the agent's body modifies content outside its owned section.

  Does NOT raise — `reapply` always grafts the operator's body around the agent's owned section
  regardless. The returned info exists so the dispatcher can log the violation, surface a UX
  warning, or quarantine the misbehaving expert without losing the agent's owned-section work.

  Guarantees:
    - Never raises on a content mismatch; every violation is reported through the return
      value only.

  Args:
    operator_body: The authoritative document body from the operator.
    agent_body: The document body produced by the section-writer agent.
    owned_expert: Flat expert name identifying the section the agent is permitted to modify.

  Returns:
    `OwnershipViolationInfo` describing the violation if the agent modified content outside its
    owned section, or `None` if the bodies agree on all non-owned content.
  """

  # Contract:
  # Never raises on a content mismatch; every violation is reported through the return
  # value only.

  op_view = _strip_owned_section(operator_body, owned_expert)
  agent_view = _strip_owned_section(agent_body, owned_expert)
  if op_view != agent_view:
    return OwnershipViolationInfo(
        expert=owned_expert,
        message=(
            f"section-writer for expert {owned_expert!r} modified content "
            "outside its owned section"
        ),
    )
  return None
