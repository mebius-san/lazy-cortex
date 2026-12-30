"""
Mechanical opt-in handler for request files.

Run by hand as `lazycortex-pilot open-request <file>` on one request in `pilot/requests/`
that is not yet in the review loop; no routine runs it, so a request nobody named stays
outside review. The handler writes only
the request-side frontmatter — `spec_role`, `request_status`, `request_class`,
the `request/draft` tag, and clearing a stale `review_result` — then
delegates the review-side opt-in shape (`review_active`, `review_round`,
`review_approved`, `review_phase`, `review_main_done`, the Waiting banner,
and the `# History` section) to lazycortex-review's own `start` verb. The
atomic commit under the `lazy-pilot.request-open` identity is still owned
here, and it carries the requests folder's note when the note's counters change. No LLM dispatch.

State table for the input file:

- **Not a request** (an attachment, the requests folder's own note, any
  file outside the requests folder) → outcome `not-a-request`, no-op.
- **Naked** (no frontmatter)
  → write fresh shape, commit, outcome `opened`.
- **Partial bootstrap** (request_status: draft, missing review_active
  or review_round or review_approved or review_phase or review_main_done
  or banner) → write the missing pieces, commit, outcome `repaired`.
- **Fully opted in** (all required keys present, banner above first H1)
  → outcome `already-opted-in`, no-op.
- **Ready-for-apply** (request_status: draft + review_result present)
  → outcome `ready-for-apply-skip`, no-op. Post-finalize state owned
  by the apply routine, not the open transition.
- **Terminal status** (request_status in {accepted, rejected})
  → outcome `terminal-state-skip`, no-op.
- **Has frontmatter but request_status is missing or set to a value that is
  neither draft nor terminal** → outcome `unknown-state-skip`, no-op
  (operator state, not script's business).

An opening that fails leaves nothing behind. On the naked and partial paths the request-side
frontmatter is written before the review-side opt-in. When that opt-in or the commit fails, the
request and the note of its requests folder get back the bytes they held before the call, so the
tree stays clean and the next call starts over.

Two splits govern who does the work here. Between code and the LLM agent: anything decidable
WITHOUT reading the body (frontmatter shape, banner) is script work, and so is carrying a routing
decision out, since `pilot_apply.py` attaches and spawns through the specs plugin's `enact-decision`
verb; the agent only routes. Between this script and the sibling plugin: the request-side
frontmatter keys are written directly here, while the review-side opt-in shape is delegated to
lazycortex-review's own CLI rather than duplicated by hand.
"""
from __future__ import annotations

import argparse
import re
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
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_git  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_stats  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_keys import DocKey, DocRole, RequestStatus, ReviewKey  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_paths import read_text, require_plugin_cli, write_text_atomic  # noqa: E402

# noinspection PyUnresolvedReferences
# waiver: flat bin/ scripts bootstrap sys.path before importing siblings, no installed package
# pylint: disable-next=import-error,wrong-import-position
from pilot_process import TerminationHold, WorkerTerminated  # noqa: E402


_REQUIRED_REVIEW_KEYS = (
    ReviewKey.ACTIVE, ReviewKey.ROUND, ReviewKey.APPROVED, ReviewKey.PHASE, ReviewKey.MAIN_DONE,
)

# The tags a review banner carries, one per phase a document under review can be in.
_BANNER_TAGS = ( "#review/in-process", "#review/action-needed", "#review/ready" )

# The sibling plugin that owns the review, and its verb that puts a document under one.
_REVIEW_CLI = "lazycortex-review"
_START_VERB = "start"
# The exit code when the review could not be opened.
_EXIT_REVIEW_FAILED = 3

# The identity an opening is committed under.
_BOT_NAME = "lazy-pilot.request-open"
_BOT_EMAIL = f"{_BOT_NAME}@bot.invalid"

# The review-side half of the opt-in shape — `review_active` / `review_round` / `review_approved`
# / `review_phase` / `review_main_done`, the Waiting banner and the `# History` section — belongs
# to lazycortex-review and is produced by its own `start` verb, never hand-written here. Two
# copies of that shape drift apart, and the coordinator then burns a repair commit on every
# request to reconcile them.
# waiver: sibling-plugin CLI subcommand flag — no constants class in this module carries it
_NO_COMMIT_FLAG = "--no-commit"

# How long the review CLI may take before the opening is given up and undone.
_BOOTSTRAP_TIMEOUT_S = 20

# The mirror tag of a request nobody has decided on yet.
_DRAFT_TAG = f"{pilot_keys.REQUEST_TAG_PREFIX}{RequestStatus.DRAFT}"

# The frontmatter a naked request file starts with.
_FRESH_FRONTMATTER = (
    "---\n"
    f"{DocKey.ROLE}: {DocRole.REQUEST}\n"
    f"{DocKey.REQUEST_STATUS}: {RequestStatus.DRAFT}\n"
    f"{DocKey.REQUEST_CLASS}: {pilot_keys.CLASS_UNKNOWN}\n"
    "tags:\n"
    f"  - {_DRAFT_TAG}\n"
    "---\n"
)


# ----------------------------------------------------------------------------------------
class State:
  """
  The states a request file is found in when it is opened.

  Attributes:
    NAKED: No frontmatter yet.
    PARTIAL: A draft that lacks a part of the review shape.
    READY: A draft under review.
    READY_FOR_APPLY: A draft whose review has finished.
    TERMINAL: A request that is accepted or rejected.
    UNKNOWN: Frontmatter without a known status.
  """

  # No frontmatter yet
  NAKED = "naked"
  # A draft that lacks a part of the review shape
  PARTIAL = "partial"
  # A draft under review
  READY = "ready"
  # A draft whose review has finished
  READY_FOR_APPLY = "ready-for-apply"
  # Accepted or rejected
  TERMINAL = "terminal"
  # Frontmatter without a known status
  UNKNOWN = "unknown-state"


# ----------------------------------------------------------------------------------------
class Outcome:
  """
  What opening a request file came to.

  Attributes:
    OPENED: A naked file got the whole shape.
    REPAIRED: A partial shape was completed.
    ALREADY_OPTED_IN: The file was under review already.
    READY_FOR_APPLY_SKIP: The finished review waits to be applied.
    TERMINAL_STATE_SKIP: The request was applied already.
    UNKNOWN_STATE_SKIP: The operator keeps the file in a state of their own.
    NOT_A_REQUEST: The file is no request.
  """

  # A naked file got the whole shape
  OPENED = "opened"
  # A partial shape was completed
  REPAIRED = "repaired"
  # The file was under review already
  ALREADY_OPTED_IN = "already-opted-in"
  # The finished review waits to be applied
  READY_FOR_APPLY_SKIP = "ready-for-apply-skip"
  # The request was applied already
  TERMINAL_STATE_SKIP = "terminal-state-skip"
  # The operator keeps the file in a state of their own
  UNKNOWN_STATE_SKIP = "unknown-state-skip"
  # The file is no request
  NOT_A_REQUEST = "not-a-request"


def _has_banner(body: str) -> bool:
  """
  Return True when `body` carries the Waiting banner above any first H1.

  Args:
    body: Markdown body text below the frontmatter block, scanned for the banner.

  Returns:
    True when a recognised review-status tag appears before the first H1 heading;
    False when the H1 comes first or no banner is found.
  """
  # scan down to the first H1: a banner tag on any line above it counts, other lines are passed over
  for line in body.splitlines():
    # guard: skip blank lines
    if not line.strip():
      continue
    if line.startswith("# "):
      return False  # H1 came first → no banner
    if any(tag in line for tag in _BANNER_TAGS):
      return True

  # the body ended with neither a banner nor an H1 — no banner
  return False


def classify(values: dict, body: str) -> str:
  """
  Classify a request file's current state from its frontmatter values and body.

  Args:
    values: Parsed frontmatter values for the file being classified.
    body: Markdown body text below the frontmatter block.

  Returns:
    One of `naked`, `partial`, `ready`, `ready-for-apply`, `terminal`, or `unknown-state`.
  """

  # Domain(pilot.requests):
  # # Request intake state table
  # A request file's place in the intake pipeline is read entirely from its own frontmatter and
  # body, never carried anywhere else: a file with no frontmatter yet has not opted in at all; a
  # draft carrying every opt-in key plus its banner is fully in the review loop; a draft missing
  # any of those pieces is only partway opted in; a draft that also carries a review result has
  # already been finalized and awaits the separate apply step, which owns that state exclusively;
  # an accepted or rejected status is terminal and closed to further opt-in; and a file that has
  # frontmatter but no status, or a status that is neither draft nor one of those two, is left
  # alone as operator state nobody but the operator should touch.

  # read the state off the frontmatter, most decisive signal first
  if not values:
    return State.NAKED
  status = values.get(DocKey.REQUEST_STATUS)
  if status in RequestStatus.TERMINAL:
    return State.TERMINAL
  if status == RequestStatus.DRAFT:
    # a finalized draft carries `review_result` until the apply-gate flips its status; that state
    # belongs to the apply-gate, and re-bootstrapping here would undo the finalize
    if values.get(ReviewKey.RESULT):
      return State.READY_FOR_APPLY

    # every required review-side key plus the banner means fully opted in
    if any(key not in values for key in _REQUIRED_REVIEW_KEYS) or not _has_banner(body):
      return State.PARTIAL
    return State.READY

  # frontmatter without a status, or with a status outside the known set, is operator state
  return State.UNKNOWN


def _unset_field(fm_text: str, key: str) -> str:
  """
  Remove the `key: …` line from `fm_text`. No-op when absent.

  Args:
    fm_text: Frontmatter text block to remove the key from.
    key: Frontmatter key whose line is removed.

  Returns:
    The frontmatter text with the matching key line removed, or the original
    text unchanged when the key is not present.
  """
  pat = re.compile(rf"(?m)^{re.escape(key)}\s*:.*\n")
  return pat.sub("", fm_text, count = 1)


def _resolve_review_cli(repo: Path) -> Path:
  """
  Resolve the `lazycortex-review` CLI binary, failing hard when it cannot be found.

  Args:
    repo: The repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    The resolved binary path.

  Raises:
    SystemExit: When no lookup stage finds the `lazycortex-review` CLI.
  """
  try:
    return require_plugin_cli(_REVIEW_CLI, repo)
  # guard: unresolved — the message names every lookup stage that was searched
  except RuntimeError as exc:
    sys.stderr.write(f"{exc}\n")
    raise SystemExit(_EXIT_REVIEW_FAILED) from None


def _bootstrap_review(file_path: Path) -> None:
  """
  Seed the review-side opt-in shape for a request file via the sibling review CLI.

  Notes:
    - Invokes the review CLI as a subprocess and leaves the resulting changes uncommitted for
      the caller to fold into its own atomic commit.

  Args:
    file_path: Request file whose review-side shape is being seeded.

  Raises:
    SystemExit: When the review CLI cannot be resolved, times out, or exits non-zero.
  """
  try:
    res = subprocess.run(
        [sys.executable, str(_resolve_review_cli(pilot_git.repo_root(file_path.parent))), _START_VERB,
         _NO_COMMIT_FLAG, str(file_path)],
        cwd = str(file_path.parent), capture_output = True, text = True, check = False,
        timeout = _BOOTSTRAP_TIMEOUT_S, encoding = "utf-8", errors = pilot_keys.DECODE_ERRORS,
    )
  # guard: a hung review CLI ends the opening instead of holding the caller
  except subprocess.TimeoutExpired:
    sys.stderr.write(
        f"{_REVIEW_CLI} start timed out after {_BOOTSTRAP_TIMEOUT_S}s "
        f"on {file_path}\n"
    )
    raise SystemExit(_EXIT_REVIEW_FAILED) from None

  # guard: a failed bootstrap leaves a half-shaped document — the opening fails with it
  if res.returncode != 0:
    sys.stderr.write(
        f"{_REVIEW_CLI} start failed on {file_path}: "
        f"exit={res.returncode} stderr={res.stderr.strip()[:240]}\n"
    )
    raise SystemExit(_EXIT_REVIEW_FAILED)


def _repair(text: str, values: dict, fm_end: int) -> str:
  """
  Bring partial frontmatter up to the canonical request-side opt-in shape.

  Args:
    text: Full file text, frontmatter and body, of the file being repaired.
    values: Parsed frontmatter values already present in the file.
    fm_end: Offset marking the end of the frontmatter block within `text`.

  Returns:
    The complete file text with the missing request keys filled in, the stale
    apply-gate discriminator cleared, and `request/draft` left as the only request mirror tag.
  """
  fm_text = text[:fm_end]

  # Spec keys: only add if missing (operator may have meaningful values)
  if DocKey.ROLE not in values:
    fm_text = pilot_frontmatter.set_scalar(fm_text, DocKey.ROLE, DocRole.REQUEST)
  if DocKey.REQUEST_CLASS not in values:
    fm_text = pilot_frontmatter.set_scalar(fm_text, DocKey.REQUEST_CLASS, pilot_keys.CLASS_UNKNOWN)

  # clear the terminal apply-gate discriminator so re-entering the review loop does not also
  # trigger the downstream apply-gate on the next md-scan tick; after a re-open it is stale
  if ReviewKey.RESULT in values:
    fm_text = _unset_field(fm_text, ReviewKey.RESULT)
  # a draft carries the draft mirror tag alone: a re-opened request drops its accepted or rejected one
  fm_text = pilot_frontmatter.sweep_tag(fm_text, pilot_keys.REQUEST_TAG_PREFIX, _DRAFT_TAG)

  # a closing fence at the very end of the file gets its line break, so whatever the review side
  # appends below it starts on a line of its own
  return fm_text.rstrip("\n") + "\n" + text[fm_end:].lstrip("\n")


def open_naked_file(file_path: Path) -> str:
  """
  Apply the mechanical opt-in transition to a request file.

  Guarantees:
    - When the delegated review-side bootstrap fails after the request-side frontmatter write has
      already landed, the file is left in a shape the next call classifies as `partial`, so a
      retry on the same file always resumes and completes the interrupted opt-in.

  Notes:
    - Writes to `file_path` and, for the `opened` and `repaired` outcomes, invokes the
      `lazycortex-review` CLI to seed the review-side shape before returning.

  Args:
    file_path: Request file to bring to the canonical opt-in shape.

  Returns:
    One of `opened`, `repaired`, `already-opted-in`, `ready-for-apply-skip`,
    `terminal-state-skip`, or `unknown-state-skip`.

  Raises:
    SystemExit: When the review CLI cannot be resolved, times out or exits non-zero, for the
      `opened` and `repaired` transitions.
    OSError: When the file cannot be read or written, or git cannot answer for the repository holding it.
    UnicodeDecodeError: When the file is not UTF-8 text.
  """

  # Contract:
  # When the delegated review-side bootstrap fails after the request-side frontmatter write has
  # already landed, the file is left in a shape the next call classifies as `partial`, so a
  # retry on the same file always resumes and completes the interrupted opt-in.

  # classify the file's current opt-in state from its frontmatter and body
  text = read_text(file_path)
  values, fm_end = pilot_frontmatter.parse(text)
  state = classify(values, text[fm_end:])

  # a naked file gets the fresh opt-in frontmatter; an empty frontmatter block the file already
  # carries is replaced, never stacked under
  if state == State.NAKED:
    write_text_atomic(file_path, _FRESH_FRONTMATTER + text[fm_end:].lstrip("\n"))
    _bootstrap_review(file_path)
    return Outcome.OPENED

  # a half-opted-in file has its frontmatter repaired and the review-side bootstrap retried
  if state == State.PARTIAL:
    write_text_atomic(file_path, _repair(text, values, fm_end))
    _bootstrap_review(file_path)
    return Outcome.REPAIRED

  # every other state is left untouched and reported by its own skip outcome
  if state == State.READY:
    return Outcome.ALREADY_OPTED_IN
  if state == State.READY_FOR_APPLY:
    return Outcome.READY_FOR_APPLY_SKIP
  if state == State.TERMINAL:
    return Outcome.TERMINAL_STATE_SKIP
  return Outcome.UNKNOWN_STATE_SKIP


def _atomic_commit(
    file_path: Path,
    *,
    author_name: str,
    author_email: str,
    subject: str,
) -> None:
  """
  Commit a request file's opt-in edit under a caller-supplied bot identity, without an icon repaint.

  Notes:
    - Also commits the note of the requests folder when its counters need updating.
    - The author identity applies to this commit only and never changes the repo's git config.
    - The operator's staged entries never ride into the commit.

  Args:
    file_path: Request file to commit.
    author_name: Git author name used for the commit.
    author_email: Git author email used for the commit.
    subject: Commit message subject.

  Raises:
    subprocess.CalledProcessError: If the commit fails, registering a new file fails, or git fails during the
      status query.
    OSError: If the requests folder, its note or a request cannot be read or written, or git cannot be run or
      cannot answer for the repository.
    ValueError: If the folder's note is not UTF-8 text, or the settings file does not read as a JSON object.
    RuntimeError: If the project's language cannot be resolved.
    pilot_paths.VaultRootError: If the content root of the spec catalog cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # The summary of the requests folder rides the same commit as its membership
  # The requests folder keeps a running summary of what it holds, and that summary is only ever
  # true the instant it is read if it changes in step with the requests it counts. Folding the
  # summary's own update into the very commit that opened or repaired a request is what keeps
  # the two from drifting apart — a separate summary commit would leave a window where the
  # displayed count disagrees with what the folder actually contains.

  # the commit carries the request file, plus the folder's note when its counters changed
  add_paths: list[str] = [str(file_path)]
  folder = pilot_requests.folder_of(file_path)
  if folder is not None and (summary := pilot_stats.refresh_text(folder)) is not None:
    write_text_atomic(folder / pilot_requests.REQUESTS_NOTE, summary)
    add_paths.append(str(folder / pilot_requests.REQUESTS_NOTE))

  # commit them under the caller's bot identity, set for this one command only, with an explicit
  # pathspec so content anyone else staged never rides along; no icon repaint rides this commit
  pilot_git.commit_paths(
      pilot_git.repo_root(file_path.parent), add_paths, subject = subject, author_name = author_name,
      author_email = author_email, repaint = False,
  )


def _find_counted_note(file_path: Path) -> Path | None:
  """
  Find the note of the requests folder a request is counted in.

  Args:
    file_path: The request.

  Returns:
    The existing folder note; None when the request lies in no requests folder or the folder has no note.
  """
  folder = pilot_requests.folder_of(file_path)
  if folder is None or not ( note := folder / pilot_requests.REQUESTS_NOTE ).is_file():
    return None
  return note


def main(argv: list[str]) -> int:
  """
  Apply the mechanical opt-in transition to a request file from the command line.

  No routine runs this command, so a request stays outside review until somebody asks for its opening.

  Guarantees:
    - A failure that raises while the request is opened or committed leaves the request and the note of its
      requests folder byte for byte as they were, so the next call starts over.
    - A SIGTERM ends the call with exit code 143 and one stderr line. A commit under way lands first and is never
      taken back. A SIGTERM that arrives earlier leaves the request and the note byte for byte as they were.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 on success, or with nothing written when the markdown file is no request; 2 when the file does not
    exist or is not a markdown file; 143 when a SIGTERM stopped the call.

  Raises:
    SystemExit: With code 2 when an argument is missing, unknown or malformed; with code 3 when the review CLI
      cannot be resolved, times out or exits non-zero while opening or repairing the file.
    subprocess.CalledProcessError: When the commit fails, registering a new file fails, or git fails during the
      status query.
    OSError: When a request or its folder's note cannot be read or written, or git cannot be run or cannot answer
      for the repository.
    ValueError: When the request or the folder's note is not UTF-8 text, or the settings file does not read as a
      JSON object.
    RuntimeError: When the project's language cannot be resolved.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Domain(pilot.requests):
  # # A request waits until its opening is asked for
  # Nothing opens the review of a request by itself. A new request stays outside review, however long, until
  # somebody asks by hand for it to be opened, and no scheduled job does it in their place. The appearance of a
  # request is therefore no decision to take it into work: which request is opened, and when, is chosen by the
  # one who asks.

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-pilot open-request")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("file", type = Path)
  parser.add_argument(
      # waiver: argparse CLI signature -- option flag + bot-identity default
      "--author-name", default = _BOT_NAME,
      # waiver: one-off human-facing message -- argparse help text
      help = "git author name for the opt-in commit",
  )
  parser.add_argument(
      # waiver: argparse CLI signature -- option flag + bot-identity default
      "--author-email", default = _BOT_EMAIL,
      # waiver: one-off human-facing message -- argparse help text
      help = "git author email for the opt-in commit",
  )
  parser.add_argument(
      # waiver: argparse CLI signature -- option flag + standard argparse action
      "--no-commit", action = "store_true",
      # waiver: one-off human-facing message -- argparse help text
      help = "apply file mutations but skip the git commit",
  )
  args = parser.parse_args(argv)
  file_path: Path = args.file.resolve()

  # guard: the named path is missing or is not a markdown document
  if not file_path.exists() or file_path.suffix.lower() != pilot_keys.MD_SUFFIX:
    sys.stderr.write(f"not a markdown file: {file_path}\n")
    return pilot_keys.EXIT_REFUSED

  # guard: an attachment or the folder's own note named by mistake is no request, and nothing about it failed
  if not pilot_requests.is_request(file_path):
    print(f"open_request: {file_path} -> {Outcome.NOT_A_REQUEST}")
    return 0

  # Domain(pilot.requests):
  # # A failed opening leaves nothing half-done
  # Opening a request succeeds or fails as a whole. When any part of it fails, whether that is putting the
  # request under review, updating the counters of the requests folder or committing the result, the request
  # and the note of the requests folder are put back exactly as they were before. Nothing half-done stays, so
  # opening the request again starts from the beginning.
  # A request can also be half opened for another reason, for example because an operator re-opened it by
  # hand. Opening such a request again completes it.

  # the bytes an opening that does not finish puts back, so a failure never leaves the worktree dirty and the next
  # call starts over
  note = _find_counted_note(file_path)
  before = { path: path.read_bytes() for path in ( file_path, note ) if path is not None }

  # a stop asked for halfway puts back what is not finished before the command ends
  TerminationHold.install()

  # open or repair the opt-in, then commit it unless the caller asked for an uncommitted run
  landed = False
  try:
    outcome = open_naked_file(file_path)
    if outcome in (Outcome.OPENED, Outcome.REPAIRED) and not args.no_commit:
      # a termination asked for meanwhile is raised only after the commit and the note that it landed
      with TerminationHold.hold():
        _atomic_commit(
            file_path, author_name = args.author_name, author_email = args.author_email,
            subject = f"{_BOT_NAME}: {file_path.name} -> {outcome}",
        )
        landed = True
  # waiver: the rollback boundary catches every exception on purpose, an exit and an interrupt included; all but
  # the asked-for termination are re-raised unchanged
  except BaseException as stop:
    if not landed:
      for path, held in before.items():
        pilot_git.restore_bytes(path, held)

    # guard: anything but the asked-for termination travels on as it arrived
    if not isinstance(stop, WorkerTerminated):
      raise
    sys.stderr.write(f"open-request: {stop}; the pass stopped\n")
    return pilot_keys.EXIT_TERMINATED
  print(f"open_request: {file_path} -> {outcome}")
  return 0
