#!/usr/bin/env python3
"""
Iconize callback: report the review-loop state of a document under review.

Invoked via stdin JSON `{"op": "when", "path": "<vault-relative>.md", "frontmatter": {...}}`.
The review loop states its current state in the document's banner callout — the first
non-empty body line after the frontmatter — as a `#review/<tag>` token, so the answer is
read from there rather than from a frontmatter key. `review_phase: awaiting-operator`,
which the submit entry writes, counts as awaiting the operator.

Two wrapper symlinks point here; the question is the invoked name (a document whose review is stopped is out of
the loop and never counts as waiting):

- `review-awaits-operator` — the document needs a human gesture before anything moves.
  A folder note (`<dir>/<dir>.md`) answers for its whole folder: it matches when any
  document of the folder is waiting, so a glance at the tree says which folder needs a human.
  A spec document that is the note of its own folder answers for itself, like any document.
- `review-in-process` — agents are actively working the document; the operator waits.
  Answered per-document only, never through a folder note.

A part of a split document shows its own state while the review of the document is open: it awaits the operator when a
question in it is unanswered, and it is in process when the review changed it.

Any error, unreadable file, or unrecognized shape returns `{"match": false}`. Never raises.
"""

from __future__ import annotations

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
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import keys as _keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position


class WaitTag:
  """
  Banner tags that mean the loop has stopped and a human gesture is the next move.

  Attributes:
    ACTION_NEEDED: Banner tag for a callout blocked on an operator decision before work can resume.
    READY: Banner tag for a callout announcing the document is ready for the operator to review.
  """

  ACTION_NEEDED = "action-needed"
  READY = "ready"


class WorkTag:
  """
  Banner tags that mean the loop's own agents hold the document right now.

  Attributes:
    IN_PROCESS: Banner tag for a callout while an agent is actively working the document.
    FINALIZING: Banner tag for a callout while the loop is closing out the document.
  """

  IN_PROCESS = "in-process"
  FINALIZING = "finalizing"


class Callback:
  """
  Iconize callback names this script answers to, resolved from its own argv[0].

  Attributes:
    AWAITS_OPERATOR: Invocation name that asks whether the document awaits an operator gesture.
    IN_PROCESS: Invocation name that asks whether the loop's own agents currently hold the document.
  """

  AWAITS_OPERATOR = "review-awaits-operator"
  IN_PROCESS = "review-in-process"


class Key:
  """
  JSON keys exchanged with the iconize host, and the frontmatter key read as a fallback.

  Attributes:
    PATH: Stdin payload key carrying the document's vault-relative path.
    MATCH: Stdout response key carrying the boolean callback answer.
    FRONTMATTER: Stdin payload key carrying the document's parsed frontmatter mapping.
    PHASE: Frontmatter key the submit entry sets, read as a fallback for the awaiting-operator state.
    DOC_TYPE: Frontmatter key naming a spec document's type; a folder's own status note never carries it.
  """

  PATH = "path"
  MATCH = "match"
  FRONTMATTER = "frontmatter"
  PHASE = "review_phase"
  DOC_TYPE = "spec_doc_type"


# the `review_phase` value the submit entry leaves behind while it waits for the operator
AWAITING_PHASE = "awaiting-operator"

# the frontmatter line that keeps a document in the review loop
REVIEW_ACTIVE_RE = re.compile(r"^review_active:\s*true\s*$")

# the frontmatter line that makes a note a typed spec document rather than its folder's own note
DOC_TYPE_RE = re.compile(rf"^{Key.DOC_TYPE}:\s*[^\s#]")

# the frontmatter line that marks a part the open review changed
PART_CHANGED_RE = re.compile(rf"^{_keys.ReviewKey.PART}:\s*{_parts.CHANGED}\s*$")

# the banner is a callout whose first line carries the state tag
BANNER_TAG_RE = re.compile(r"^>\s*\[!\w+\][^#\n]*#review/([a-z-]+)\s*$")


def _vault_root() -> Path:
  """
  Locate the vault root the callback was invoked against.

  Returns:
    The process working directory, which the iconize worker sets to the vault root.
  """
  # the iconize worker launches every callback with the vault root as cwd and sends a path relative to
  # that root; the vault may sit below the git toplevel, and the shipped file's own parents point into
  # the plugin tree, so neither of those can stand in for it
  return Path.cwd()


def _banner_tag(text: str) -> str | None:
  """
  Read the review state tag out of a document's banner callout.

  Args:
    text: Full document text to scan for the banner callout.

  Returns:
    The tag following `#review/` on the banner line, or None when the document carries
    no banner.
  """
  lines = text.splitlines()
  start = 0

  # skip the frontmatter block so the banner is the first body line examined
  if lines and lines[0].strip() == "---":
    for idx, line in enumerate(lines[1:], start = 1):
      if line.strip() == "---":
        start = idx + 1
        break
  for line in lines[start:]:
    # guard: the banner is the first non-empty body line; anything else means none is present
    if not line.strip():
      continue
    tag_match = BANNER_TAG_RE.match(line)
    return tag_match.group(1) if tag_match else None
  return None


def _has_frontmatter_line(text: str, pattern: re.Pattern[str]) -> bool:
  """
  Report whether a document's frontmatter holds a line of a given shape.

  Args:
    text: Full document text.
    pattern: The shape, matched from the start of the line.

  Returns:
    True when a line of the leading frontmatter block matches.
  """
  lines = text.splitlines()

  # guard: a document without a leading frontmatter block holds no such line
  if not lines or lines[0].strip() != "---":
    return False

  # only the lines up to the closing fence are frontmatter
  for line in lines[1:]:
    if line.strip() == "---":
      break
    if pattern.match(line):
      return True
  return False


def _is_folder_note(path: str) -> bool:
  """
  Report whether a path is the note standing in for its own folder.

  Args:
    path: Vault-relative path being tested.

  Returns:
    True when the file stem equals the name of the directory holding it — the
    `{{folder_name}}` shape the folder-notes plugin resolves.
  """
  note = Path(path)
  return note.stem == note.parent.name


def _list_documents(folder: Path) -> list[Path]:
  """
  List the markdown documents a folder note answers for.

  Args:
    folder: The folder whose note is asked.

  Returns:
    The markdown files of the folder, its own note aside, and those of each document's own folder in it; empty when
    the folder cannot be listed.
  """
  # a subfolder whose note is a typed document is that document; any other subfolder answers for itself
  found: list[Path] = []
  for entry in _list_entries(folder):
    if entry.is_dir():
      if _is_typed(entry / f"{entry.name}.md"):
        found.extend(_list_entries(entry))
    elif entry.stem != folder.name:
      found.append(entry)

  # only the markdown files among them are documents
  # waiver: filesystem extension idiom, not a domain constant
  return [ entry for entry in found if entry.suffix == ".md" and entry.is_file() ]


def _list_entries(folder: Path) -> list[Path]:
  """
  List what lies directly in a folder.

  Args:
    folder: The folder.

  Returns:
    The entries, sorted; empty when the folder cannot be listed.
  """
  try:
    return sorted(folder.iterdir())
  except OSError:
    return []


def _is_typed(note: Path) -> bool:
  """
  Report whether a note is a typed spec document.

  Args:
    note: The note.

  Returns:
    True when its frontmatter names a document type; False when it does not or the note cannot be read.
  """
  try:
    # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
    return _has_frontmatter_line(note.read_text(encoding = "utf-8"), DOC_TYPE_RE)
  except (OSError, UnicodeDecodeError):
    return False


def _has_waiting_sibling(root: Path, path: str) -> bool:
  """
  Report whether any document a folder note answers for is waiting on the operator.

  A folder carries the state of what it holds: the operator scanning the tree wants the
  folder to say "something in here needs you" without opening it.

  Args:
    root: Vault root the path is resolved against.
    path: Folder note's own vault-relative path; its parent directory is what gets scanned.

  Returns:
    True when at least one document of the folder still in review is parked for a human gesture; a document whose
    review is stopped never counts, whatever banner it still carries.
  """

  # Domain(review.lifecycle):
  # # A stopped review never makes its folder wait
  # A folder reads as waiting on the operator when a document in it is in review and parked for a human gesture. A
  # document whose review is stopped is out of the loop and asks for nothing, whatever banner it still carries, so
  # it never makes its folder read as waiting.

  # the folder note itself is never among them, or the answer would be circular
  for entry in _list_documents((root / path).parent):
    try:
      # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
      text = entry.read_text(encoding = "utf-8")
    except (OSError, UnicodeDecodeError):
      continue
    is_waiting = _banner_tag(text) in { WaitTag.ACTION_NEEDED, WaitTag.READY }
    if is_waiting and _has_frontmatter_line(text, REVIEW_ACTIVE_RE):
      return True
  return False


def _read_part(part: Path) -> str | None:
  """
  Read a part of a split document whose review is open.

  Args:
    part: The file.

  Returns:
    The file's text; None when the file is no part of a document, when no review of its document is open, or when a
    file cannot be read.
  """
  try:
    note = _parts.find_note(part)

    # guard: only a part of a document under review has a state of its own
    # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
    if note is None or not _has_frontmatter_line(note.read_text(encoding = "utf-8"), REVIEW_ACTIVE_RE):
      return None
    # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
    return part.read_text(encoding = "utf-8")
  except (OSError, UnicodeDecodeError):
    return None


def is_awaiting_operator(path: str, frontmatter: dict) -> bool:
  """
  Report whether the document at `path` is parked waiting for a human gesture.

  A folder note answers for its whole folder: it matches when any document of the folder is
  waiting, so the tree shows which folder needs attention without being opened. A spec
  document that is the note of its own folder answers for itself.

  Args:
    path: Document's vault-relative path.
    frontmatter: Document's parsed frontmatter mapping from the callback payload.

  Returns:
    True when the banner carries a state that stops the loop for the operator, when the
    submit entry has parked the document in the awaiting-operator phase, when the path
    is a folder note holding a waiting document, or when it is a part with an unanswered question in it.
  """
  # the submit entry answers in frontmatter; the ordinary loop answers in the banner
  if isinstance(frontmatter, dict) and frontmatter.get(Key.PHASE) == AWAITING_PHASE:
    return True

  # a part has no banner: the unanswered questions in its text say whether it waits
  root = _vault_root()
  if (part := _read_part(root / path)) is not None:
    return _banner.is_waiting(part)

  # a folder note carries no banner of its own — it reports what its folder holds; a typed spec document in that
  # place is the document itself
  if _is_folder_note(path) and not _is_typed(root / path):
    return _has_waiting_sibling(root, path)

  # the document itself is the source of truth; an unreadable one simply does not match
  try:
    # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
    text = (root / path).read_text(encoding = "utf-8")
  except (OSError, UnicodeDecodeError):
    return False
  return _banner_tag(text) in { WaitTag.ACTION_NEEDED, WaitTag.READY }


def is_in_process(path: str) -> bool:
  """
  Report whether the review loop's own agents hold the document at `path` right now.

  Answered per-document only — folder notes never aggregate this state, so the tree
  highlights folders solely for the states that need a human.

  Args:
    path: Document's vault-relative path.

  Returns:
    True when the banner carries a working state, or the path is a part the open review of its document changed;
    False otherwise.
  """
  # a part has no banner: the mark says whether the open review changed it
  root = _vault_root()
  if (part := _read_part(root / path)) is not None:
    return _has_frontmatter_line(part, PART_CHANGED_RE)

  # the document itself is the source of truth; an unreadable one simply does not match
  try:
    # waiver: stdlib text-mode tokens; a named constant would only move them away from the call
    text = (root / path).read_text(encoding = "utf-8")
  except (OSError, UnicodeDecodeError):
    return False
  return _banner_tag(text) in { WorkTag.IN_PROCESS, WorkTag.FINALIZING }


def main() -> int:
  """
  Run the iconize callback: answer the review-state question named by argv[0].

  Returns:
    Process exit code; always 0 on a completed run.
  """
  try:
    payload = json.loads(sys.stdin.read() or "{}")
  except (OSError, ValueError):
    payload = {}

  # a payload that is no object asks nothing
  payload = payload if isinstance(payload, dict) else {}
  path = payload.get(Key.PATH, "")
  frontmatter = payload.get(Key.FRONTMATTER) or {}
  question = Path(sys.argv[0]).name

  # answer the question named by argv[0]; a missing or non-string path never matches
  if not isinstance(path, str) or not path:
    match = False
  elif question == Callback.AWAITS_OPERATOR:
    match = is_awaiting_operator(path, frontmatter)
  elif question == Callback.IN_PROCESS:
    match = is_in_process(path)
  else:
    match = False
  sys.stdout.write(json.dumps({ Key.MATCH: match }))
  return 0


if __name__ == "__main__":
  sys.exit(main())
