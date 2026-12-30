"""`/lazy-review.start <file>` — open a document for review.

Single atomic commit that:

- Sets frontmatter `review_active: true`. A fresh document also gets the
  seeds `review_round: 1`, `review_approved: false`, `review_phase: main`,
  `review_main_done: []`; keys already present (for example after a
  `/lazy-review.stop`) are kept as they stand, so a start after a stop
  resumes the stopped cycle. The surgical line-edit keeps everything
  else byte-for-byte. The phase keys make the bootstrap complete: the
  coordinator's entry wake finds nothing to write and only dispatches
  the opening turn.
- Clears `review_result` if a prior finalize left it on the file —
  re-opening for review must reset the terminal apply-gate
  discriminator.
- Inserts the initial Waiting banner above the first H1.
- Appends an empty `# Review log` section (tagged
  `#protected/review/log`, with an HTML-comment one-line explainer in
  the vault's language under the tag) at the end of the body when the
  document does not carry one yet — `commit-doc` appends the
  coordinator's entries into this section. A `# History` the document
  brought from an earlier review stays as it is above the log.

The commit is made under the OPERATOR's git identity and carries no
trailer; the coordinator watch picks up the `review_active` transition,
and the review-entry trigger fires for any commit author.

Returns 0 on success, 2 when the file doesn't exist or isn't a
markdown file.
"""
from __future__ import annotations

import argparse
import subprocess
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
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import banner as _banner  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import body as _body  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import job_markers as _job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_journal as _journal  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_language as _language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_note_ops as _note_ops  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_class as _doc_class  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import finalize as _finalize  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import size_gate as _size_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from keys import Phase, ReviewKey  # noqa: E402


# The per-cycle autorun choices a review entry removes from the frontmatter.
_AUTORUN_KEYS = ( ReviewKey.SKIP_VALIDATION, ReviewKey.AUTORUN, ReviewKey.AUTORUN_CYCLES )

# Git's per-path magic prefix that makes one path argument a literal name. A git call that can run a hook marks its
# paths with it; the global `--literal-pathspecs` option would reach the hook's environment.
_LITERAL_MAGIC = ":(literal)"


def open_review(file_path: Path, *, expert: str | None = None) -> bool:
  """
  Apply the bootstrap mutations to `file_path`.

  Guarantees:
    - An already-set review round, approval, phase, or main-writer done-list value survives
      the call unchanged; only a missing key is seeded.
    - Opening a document that still carries a prior finalize's terminal outcome clears
      `review_result` from the frontmatter and strips the terminal status callout from the body.
    - Seeding the review log and refreshing the explainers touches only the review's own journals; an
      example of one inside a code fence and every other byte of the body stay as they are.
    - The body's line endings, LF or CRLF, are kept.
    - Opening a document that carries no `review_round` yet, a fresh cycle, clears the verdicts recorded for it in
      the marker sidecar, so the cycle starts without the verdicts of the cycle that closed before it; a document
      that carries a round, in its loop or parked by a stop, keeps its verdicts.
    - Opening clears `review_skip_validation`, `review_autorun`, and `review_autorun_cycles`
      from the frontmatter, so each review cycle starts without the previous cycle's choices.

  Args:
    file_path: The markdown document to open for review; rewritten in place.
    expert: Optional per-document main-writer override; writes `review_expert` when provided.

  Returns:
    `True` if anything changed; `False` if the file was already opted-in and fully bootstrapped
    (idempotent re-run).

  Raises:
    ParseError: If the document has an opening frontmatter fence with no matching closing fence.
    OSError: If the document cannot be read, or the verdicts recorded in the marker sidecar cannot be read or
      cleared.
    RuntimeError: If a settings file is found for the edit-marker style but no core CLI is resolvable, or the
      document's language cannot be resolved.
  """

  # Domain(review.lifecycle):
  # # Opening a document seeds the round machine once and resumes a stopped cycle
  # A document entering review for the first time is seeded with round one, the opening writer
  # phase, an empty done-list for that phase's writers, and not yet approved — the exact state
  # the coordinator's own bootstrap would produce, so its first wake has nothing left to write
  # and only dispatches the opening turn. Seeding fills only what is missing: a document that
  # already carries a round, approval, phase or done-list, such as one parked by a stop, keeps
  # them, so entering review again resumes the stopped cycle from where it was paused instead
  # of returning the document to the starting state. Re-opening a document that still carries
  # a prior finalize's terminal outcome clears that outcome everywhere it was recorded — the
  # frontmatter discriminator a downstream consumer gates on, and the landing marker shown
  # above the document's first heading — because entering review again means the outcome
  # no longer describes the document.

  # the edits run on LF text; the document's own ending comes back once, on write
  text = _atomic_io.read_text(file_path)
  new_text, ending = _atomic_io.to_lf(text)

  # Contract:
  # Opening a document that carries no `review_round`, a fresh cycle, clears the verdicts recorded for it in the
  # marker sidecar; a document that carries a round, in its loop or parked by a stop, keeps its verdicts.

  # a document with no round opens a fresh cycle, which carries no verdict of the cycle that closed before it;
  # a document that has a round is in its loop or parked by a stop, and keeps the verdict of the cycle it is in
  is_resumed = ReviewKey.ROUND in _fm.parse(new_text)[0]
  if not is_resumed:
    _job_markers.clear_cycle_verdicts(_finalize.query_repo_root_for(file_path), file_path)

  # the document enters its loop, and the keys seeded below are read from the result
  new_text = _fm.set_field(new_text, ReviewKey.ACTIVE, True)
  meta, _ = _fm.parse(new_text)

  # Contract:
  # An already-set `review_round`, `review_approved`, `review_phase`, or
  # `review_main_done` value survives this call unchanged; only a missing
  # key is seeded.

  # seed only the round-machine keys still missing from frontmatter
  if ReviewKey.ROUND not in meta:
    new_text = _fm.set_field(new_text, ReviewKey.ROUND, 1)
  if ReviewKey.APPROVED not in meta:
    new_text = _fm.set_field(new_text, ReviewKey.APPROVED, False)

  # seed the phase machinery too, so the coordinator's entry wake finds a fully
  # bootstrapped document and has nothing to commit — it only dispatches the
  # opening turn (sidecar writes are free).
  if ReviewKey.PHASE not in meta:
    new_text = _fm.set_field(new_text, ReviewKey.PHASE, Phase.MAIN)
  if ReviewKey.MAIN_DONE not in meta:
    new_text = _fm.set_field(new_text, ReviewKey.MAIN_DONE, [])

  # pin the cycle's edit-marker style from the repo settings — every later consumer
  # (dispatch, strip-markup, finalize) reads the pin, so a settings change mid-cycle
  # never reaches this review. An existing pin survives the idempotent re-run.
  if ReviewKey.MARKER_STYLE not in meta:
    new_text = _fm.set_field(
        new_text, ReviewKey.MARKER_STYLE, _finalize.read_settings_edit_marker_style(file_path)
    )

  # clear the terminal apply-gate discriminator if a prior finalize
  # left it on the file. Re-opening for review means the apply-gate
  # has nothing to act on yet — its trigger is the *next* finalize.
  if ReviewKey.RESULT in meta:
    new_text = _fm.unset_field(new_text, ReviewKey.RESULT)

  # drop the previous cycle's autorun and skip-validation choices: each review cycle
  # starts with the operator choosing them afresh.
  for key in _AUTORUN_KEYS:
    if key in meta:
      new_text = _fm.unset_field(new_text, key)

  # seed the per-document main-writer override when the caller names one.
  if expert:
    new_text = _fm.set_field(new_text, ReviewKey.EXPERT, expert)

  # Contract:
  # Opening a document that still carries a prior finalize's terminal outcome
  # clears `review_result` from the frontmatter and strips the terminal status
  # callout from the body.

  # re-opening a finalized doc: strip the prior cycle's `#status/<state>` landing
  # callout from body. Symmetric with the `review_result` frontmatter clear above —
  # both are terminal markers from the previous finalize and no longer apply while
  # the doc is back in active review (Bug 121).
  _, body = _fm.parse(new_text)
  fm_text = new_text[: len(new_text) - len(body)]
  body = _body.strip_status_callout(body)
  if _banner.extract(body) is None:
    # the phase in effect after the seeding block above — Phase.MAIN when it was just
    # seeded, or a stale non-main phase surviving a re-open — never the hardcoded writer
    # label, so a re-open with e.g. review_phase: validators paints the same context the
    # coordinator's own entry wake would derive, instead of repainting it right after.
    context_label = _note_ops.waiting_context_for_phase(
        meta.get(ReviewKey.PHASE, Phase.MAIN),
    )
    body = _banner.replace_banner(
        body, _banner.State.IN_PROCESS,
        waiting_context = context_label,
        lang = _language.resolve_language(file_path),
    )

  # Contract:
  # Seeding the review log and refreshing the explainers touches only the review's own journals;
  # an example of one inside a code fence and every other byte of the body stay as they are.

  # Contract:
  # The body's line endings, LF or CRLF, are kept.

  # the review log is the last section of a document under review; a review resumed after a stop goes on in the log
  # it has, which in a review older than the log is the document's history section
  new_text = _journal.open_log(fm_text + body, _language.resolve_language(file_path), is_resumed = is_resumed,
                                ending = ending)

  # write back with the original line endings, only when the bootstrap changed something
  new_text = _atomic_io.restore_ending(new_text, ending)
  if new_text == text:
    return False
  _atomic_io.write_text_atomic(file_path, new_text)
  return True


def _atomic_commit(file_path: Path) -> None:
  """
  Commit the file under the caller's git identity with a human-shaped subject and no Doc-Review trailer.

  Args:
    file_path: Document to stage and commit; the commit carries only this file, and its file name is taken
      literally, never as a pattern.
  """
  # the document is staged from its own folder, under its literal name, never as a pattern; the name is marked per
  # path, so the hooks these calls run see no global pathspec option in their environment
  cwd = file_path.parent
  subprocess.run(
      ["git", "add", "--", f"{_LITERAL_MAGIC}{file_path.name}"],
      cwd = cwd, check = True, capture_output = True,
  )

  # the pathspec keeps a concurrently staged foreign file out of the opt-in commit
  subprocess.run(
      [
          "git", "commit", "-q",
          "-m", f"review: opt-in {file_path.name}", "--", f"{_LITERAL_MAGIC}{file_path.name}",
      ],
      cwd = cwd, check = True, capture_output = True,
  )


def main(argv: list[str]) -> int:
  """
  Open a document for review from the command line.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 on success, 2 when the file does not exist or is not a markdown file.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog="lazy-review.start")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file", type=Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--expert", default=None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--no-commit", action="store_true",
                      # waiver: argparse CLI signature, not a domain key
                      help="apply bootstrap mutations but do not commit")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--size-checked", action="store_true",
                      # waiver: argparse CLI signature, not a domain key
                      help="open the review without asking the spec catalog whether to split the document first")
  args = parser.parse_args(argv)
  file_path: Path = args.file.resolve()

  # guard: the named path is missing or is not a markdown document
  # waiver: filesystem path idiom
  if not file_path.exists() or file_path.suffix.lower() != ".md":
    sys.stderr.write(f"not a markdown file: {file_path}\n")
    return 2

  # guard: a document that has outgrown its limit is split first, and the spec catalog opens the review afterwards
  if not args.size_checked:
    writer = next(iter(_doc_class.resolve_main_writers(file_path, args.expert) or ()), None)
    if _size_gate.needs_split(file_path, then = _size_gate.THEN_START, writer = writer, expert = args.expert):
      print(f"split first: {file_path}")
      return 0

  # open the review, then commit the opt-in unless the caller asked for an uncommitted run
  changed = open_review(file_path, expert=args.expert)
  if changed and not args.no_commit:
    _atomic_commit(file_path)
  print(f"opted in: {file_path} (changed={changed})")
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
