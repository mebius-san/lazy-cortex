"""
Read-only verb that lists the validation sections of a plan and the documents each one names.

Gives the spec coordinator the sections a review sent back to source documents, with the files each section asks to
change, so the coordinator reads them from one answer instead of searching the plan text itself.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import SpecKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The named groups of the patterns below.
_G_TITLE = "title"
_G_OWNER = "owner"
_G_SECTION = "section"
_G_PATH = "path"
# An H1 heading line: one `#`, a space, then the title.
_H1_RE = re.compile(rf"^# (?P<{_G_TITLE}>\S.*?)\s*$")
# The owner tag that opens a validation section: `#expert/<owner>/<section-id>`, two non-empty segments.
_OWNER_TAG_RE = re.compile(rf"^#expert/(?P<{_G_OWNER}>[^/\s]+)/(?P<{_G_SECTION}>[^/\s]+)$")
# A repo-relative markdown path: at least one `/`, ending in `.md`, never the tail of an absolute path or a word.
_DOC_PATH_RE = re.compile(rf"(?<![\w./-])(?P<{_G_PATH}>[\w.-]+(?:/[\w.-]+)+\.md)(?![\w/-])")

# The verb's output keys.
_PLAN = "plan"
_REVIEW_RESULT = "review_result"
_SECTIONS = "sections"
_SECTION_ID = "section_id"
_OWNER = "owner"
_HEADING = "heading"
_START_LINE = "start_line"
_END_LINE = "end_line"
_DOCUMENTS = "documents"
_MISSING = "missing"
_ERROR = "error"

# The verb's exit codes.
_EXIT_OK = 0
_EXIT_REFUSED = 1


def _named_paths(lines: list[str], fenced: list[bool], own: str) -> list[str]:
  """
  Collect the repo-relative markdown paths named on the prose lines of a section.

  Args:
    lines: Lines of the section body.
    fenced: Per-line flags, true for a line inside a fenced block; its length matches `lines`.
    own: Repo-relative path of the plan itself, which is never collected.

  Returns:
    The distinct paths in order of first appearance.
  """

  # every path on a prose line, once, in order of first appearance; the plan's own path is no document to change
  named: list[str] = []
  for line, in_fence in zip(lines, fenced, strict = True):
    # guard: a fenced line quotes code, never names a document
    if in_fence:
      continue
    for match in _DOC_PATH_RE.finditer(line):
      path = match[_G_PATH]
      if path != own and path not in named:
        named.append(path)
  return named


def find_sections(text: str, *, root: Path, own: str) -> list[dict[str, str | int | list[str]]]:
  """
  Find the validation sections of a plan and the documents each one names.

  Answers which parts of a plan are owned by an expert's validation and which source documents they point at.

  Args:
    text: Full text of the plan, frontmatter included.
    root: Checkout root against which a named path is tested for existence.
    own: Repo-relative path of the plan itself, which is never listed as a document.

  Returns:
    One entry per validation section in file order, carrying the section id, the owner, the heading text, the first
    and last line of the section, the named documents that exist and the named paths that do not.
  """

  lines = spec_frontmatter.split_lines(text)
  fenced = spec_frontmatter.fenced_lines(lines)
  _, body_offset = spec_frontmatter.block(text)
  first_body_line = text[:body_offset].count("\n")

  # Domain(review.markup):
  # # Validation sections of a plan
  # A plan under review is cut into sections by its level-1 headings. A heading opens a validation section when
  # the first non-blank line below it is an owner tag, which names the expert that owns the section and the
  # section's id. The section runs to the next level-1 heading, so deeper headings never end it. A heading or a
  # tag inside a fenced block is quoted text and never counts. The documents a section asks to change are the
  # repo-relative markdown paths written on its prose lines; a path whose file does not exist is reported apart
  # from those that do.

  # every H1 heading of the body outside a fence, in file order
  headings = [
    index for index in range(first_body_line, len(lines))
    if not fenced[index] and _H1_RE.match(lines[index])
  ]

  # each heading whose first content line is an owner tag opens a section that runs to the next heading
  sections: list[dict[str, str | int | list[str]]] = []
  for position, start in enumerate(headings):
    end = headings[position + 1] if position + 1 < len(headings) else len(lines)
    tag_index = next(( index for index in range(start + 1, end) if lines[index].strip() ), None)
    tag = _OWNER_TAG_RE.match(lines[tag_index].strip()) if tag_index is not None else None

    # guard: an untagged heading or one carrying another tag is no validation section
    if tag is None or tag_index is None or fenced[tag_index]:
      continue
    named = _named_paths(lines[tag_index + 1:end], fenced[tag_index + 1:end], own)
    title = _H1_RE.match(lines[start])
    sections.append({
        _SECTION_ID: tag[_G_SECTION],
        _OWNER: tag[_G_OWNER],
        _HEADING: title[_G_TITLE] if title else "",
        _START_LINE: start + 1,
        _END_LINE: end,
        _DOCUMENTS: [ path for path in named if (root / path).is_file() ],
        _MISSING: [ path for path in named if not (root / path).is_file() ],
    })
  return sections


def main(argv: list[str]) -> int:
  """
  Print the review result and the validation sections of a plan as one JSON object.

  Gives the spec coordinator a single answer about which sections of a plan await a source change and which documents
  they name.

  Guarantees:
    - Never modifies the plan; its bytes are identical after the call.
    - A section is every level-1 heading outside a fenced block whose first non-blank line is a
      `#expert/<owner>/<section-id>` tag, and it runs to the next level-1 heading outside a fence, so deeper headings
      never cut it.
    - A document path is taken only from prose lines outside fences, is repo-relative with at least one `/`, ends in
      `.md` and is never the plan's own path; paths are deduplicated in order of first appearance and split into
      `documents` (existing file) and `missing`.
    - Exit code 0 prints an object with `plan`, `review_result` and `sections`; exit code 1 prints an object with
      `error` when the plan file is missing.

  Args:
    argv: Command-line arguments without the program name: the plan path, then an optional `--repo` checkout root.

  Returns:
    The process exit code, 0 on success and 1 when the plan file is missing.
  """

  # Contract:
  # The verb is read-only: the plan stays byte-identical.
  # A section is every level-1 heading outside a fenced block whose first non-blank line is a
  # `#expert/<owner>/<section-id>` tag, running to the next level-1 heading outside a fence; deeper headings never
  # cut it, so a level-1 heading such as `# Architect review` is never missed.
  # A document path is taken only from prose lines outside fences, repo-relative with at least one `/`, ending in
  # `.md`, never the plan's own path, deduplicated in order of first appearance, and split into `documents` (the
  # file exists) and `missing`.
  # Exit code 0 prints `plan`, `review_result` and `sections`; exit code 1 prints `error` when the plan file
  # is missing.

  # parse the verb's arguments
  ap = argparse.ArgumentParser(prog = "source-sections")
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("plan")
  # waiver: argparse CLI signature, not a domain key
  ap.add_argument("--repo", default = None)
  args = ap.parse_args(argv)

  # resolve the plan against the checkout root; an absolute argument wins over it
  root = spec_locator.query_repo_root(args.repo)
  plan = (root / args.plan).resolve()

  # guard: only an existing plan has sections to read
  if not plan.is_file():
    print(json.dumps({ _ERROR: f"plan not found: {plan}" }))
    return _EXIT_REFUSED

  # the plan's own path, repo-relative when it sits under the root, so it is never listed as a document to change
  try:
    own = plan.relative_to(root.resolve()).as_posix()
  except ValueError:
    own = plan.as_posix()

  # read the plan once and answer with its review result and its validation sections
  text = plan.read_text(encoding = "utf-8")
  meta, _ = spec_frontmatter.parse(text)
  print(json.dumps({
      _PLAN: own,
      _REVIEW_RESULT: meta.get(SpecKey.REVIEW_RESULT) or None,
      _SECTIONS: find_sections(text, root = root.resolve(), own = own),
  }))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
