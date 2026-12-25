"""
`commit-doc` — the coordinator's one commit per wake.

Commits the working-tree state of one review document under the coordinator's registered
git identity, with the `Doc-Review-Phase: mechanical` trailer and the document's icon
repaint folded into the same commit (via `git_ops.commit_mechanical`, the same machinery
the postman uses). The coordinator never runs a raw `git commit`: every pen write of a
wake — question callouts, command mini-plan marks, `# History` lines, verb-made
frontmatter and banner writes — lands through this verb, once, at the end of the wake.

A wake that changed nothing is a clean no-op: when the document is unmodified, no history
line was handed over and the repaint finds nothing to touch, no commit is made and `{"committed": false}` is printed.

The author identity comes from the consumer's `experts["review.coordinator"]`
`git_author` entry (seeded at install time); a checkout without one falls back to the
`review.coordinator@bot.invalid` default so the commit is still recognisable.
"""
from __future__ import annotations

import argparse
import json
import os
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
import review_locator as _review_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import SettingsReadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import BotIdentity, JobKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from review_termination_hold import TerminationHold  # noqa: E402


# The coordinator's expert name; its registered settings identity wins over the shipped fallback.
_COORDINATOR_EXPERT = "review.coordinator"


# ----------------------------------------------------------------------------------------
class _HistoryWire:
  """
  The core verb that places a `# History` line, as this verb calls it (dev.plugin-boundaries § 1c).

  Attributes:
    VERB: The `lazycortex-core` subcommand.
    LINE_FLAG: The flag carrying the line text.
  """

  # The `lazycortex-core` subcommand.
  VERB = "history-append"
  # The flag carrying the line text.
  LINE_FLAG = "--line"


def _append_history(repo: Path, file_path: Path, lines: tuple[str, ...]) -> None:
  """
  Land the coordinator's history lines on the document through the core verb.

  The section's shape — day groups under `#### <date>`, one bullet per line — is the core
  plugin's to keep, so the coordinator hands over text only and this verb hands it on.

  Args:
    repo: Repository root the core-CLI resolver's dev fallback is tried against.
    file_path: Absolute path to the review document.
    lines: The lines to record, in order, each without a leading bullet.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or refuses a line.
    WorkerTerminated: When the runtime asked the worker to stop; a line under way is finished first, and the
      lines after it are not appended.
  """
  # guard: nothing to journal this wake
  if not lines:
    return
  # no core CLI reachable raises — the line cannot land, and a silent skip would lose it
  cli = _git_ops.require_core_cli(repo)
  for line in lines:
    # a stop asked for meanwhile waits for the verb, which killed midway would leave its temp file behind
    with TerminationHold.hold():
      proc = subprocess.run(
          [sys.executable, str(cli), _HistoryWire.VERB, str(file_path), _HistoryWire.LINE_FLAG, line],
          cwd = str(repo), capture_output = True, text = True, check = False, encoding = "utf-8",
          # waiver: stdlib decode-error mode, not a domain constant
          errors = "replace",
      )

    # guard: the verb refused (empty line, no section it could create) — surface its own message
    if proc.returncode != 0:
      raise RuntimeError(f"history-append refused: {proc.stderr.strip() or proc.stdout.strip()}")


def _coordinator_author(settings_root: Path) -> dict:
  """
  Resolve the coordinator's git author identity from the consumer's settings.

  Notes:
    - Core routes the daemon-read `experts` section to the checkout toplevel, whatever `settings_root` is.

  Args:
    settings_root: The document's nearest settings root.

  Returns:
    Mapping with `name` and `email` keys — the registered `git_author` of the
    `review.coordinator` expert, or the shipped fallback identity when the settings
    or the entry are absent or unreadable.

  Raises:
    RuntimeError: When no core CLI is resolvable.
  """
  # the identity core and the pump know the coordinator by — the merged view, local overlay included
  try:
    experts = _core_settings.read_merged_sections(settings_root, JobKey.EXPERTS)[JobKey.EXPERTS]
  except SettingsReadError:
    experts = {}
  # waiver: 'git_author' is lazy.settings.json's own wire-shape key, not a keys.py-promoted constant
  author = experts.get(_COORDINATOR_EXPERT, {}).get("git_author", {})

  # guard: an entry without both fields would half-apply — fall back whole
  if not isinstance(author, dict) or not author.get(JobKey.NAME) or not author.get(JobKey.EMAIL):
    return {JobKey.NAME: _COORDINATOR_EXPERT, JobKey.EMAIL: BotIdentity.COORDINATOR_EMAIL}
  return {JobKey.NAME: author[JobKey.NAME], JobKey.EMAIL: author[JobKey.EMAIL]}


def commit_doc(
    repo: Path, file_path: Path, subject: str, *,
    extra_paths: tuple[str, ...] = (), history: tuple[str, ...] = (), is_repainted: bool = True,
) -> dict:
  """
  Commit the document's working-tree state as the coordinator's single wake commit.

  Guarantees:
    - Commits nothing when the document is unmodified, no extra path is dirty (an untracked one counts as dirty,
      whatever the repository's untracked-files setting says), no history line was handed over, and the icon
      repaint has nothing to touch; a no-op wake leaves the repository's history untouched. A handed-over history
      line always makes the wake commit.
    - When the repository's status cannot be read (`git status` exits non-zero), the call raises `RuntimeError`
      and writes nothing: no history line is appended and nothing is committed.

  Args:
    repo: Repository root.
    file_path: Absolute path to the review document.
    subject: Commit subject line, written verbatim.
    extra_paths: Repo-relative paths the wake also landed — the attachments a `collect-job`
      put beside the document — committed together with it; each is taken literally, never as a pattern, in the
      dirty check and in the commit, and an untracked one is found whatever the repository's status settings say.
    history: The wake's `# History` lines, appended through the core verb before the commit.
    is_repainted: Whether the document's icon repaint runs and rides the commit.

  Returns:
    `{"committed": true, "sha": <sha>}` when a commit was made, or `{"committed": false}`
    when nothing this wake touched is dirty.

  Raises:
    RuntimeError: When `git status` fails (nothing is written), or when a history line cannot be landed (no core
      CLI, or the verb refused it).
    WorkerTerminated: When the runtime asked the worker to stop; a history line or a commit under way is finished
      first, and history lines already appended may be left uncommitted.
  """
  rel = str(file_path.relative_to(repo))
  proc = subprocess.run(
      # waiver: git CLI vocabulary
      [ "git", "-C", str(repo), "--literal-pathspecs", "status", "--porcelain", "-z", "--untracked-files=all",
        "--", rel, *extra_paths ],
      # the listing is captured as bytes: text mode would turn a carriage return inside a name into a line feed
      capture_output = True, check = False,
  )

  # guard: a status git could not give says nothing about what is dirty, so the wake is refused before its
  # journal line is written
  if proc.returncode != 0:
    raise RuntimeError(f"git status failed: {os.fsdecode(proc.stderr).strip()}")
  status = os.fsdecode(proc.stdout).strip()

  # the journal line lands after the status read and rides in this same commit
  _append_history(repo, file_path, history)
  extras = _git_ops.repaint_inline(repo, [rel]) if is_repainted else []

  # Contract:
  # A wake that leaves the document unmodified, every extra path clean (an untracked one counts as dirty, whatever
  # the repository's untracked-files setting says), no history line handed over and the icon repaint untouched
  # commits nothing; the repository's history gains no entry for a no-op wake. A handed-over history line ALWAYS
  # makes the wake commit.

  # Contract:
  # When the repository's status cannot be read (`git status` exits non-zero), the call raises `RuntimeError` and
  # writes nothing: no history line is appended and nothing is committed.

  # guard: nothing changed this wake — no commit, and saying so is the verb's contract
  if not status and not history and not extras:
    return {"committed": False}
  sha = _git_ops.commit_mechanical(
      repo, file_path, author = _coordinator_author(_core_settings.query_settings_root_for(file_path)),
      message = subject, extra_paths = tuple(extra_paths), is_repainted = is_repainted,
  )
  # waiver: 'committed'/'sha' are this verb's own wire-shape keys, printed for the coordinator to read
  return {"committed": True, "sha": sha}


def main(argv: list[str]) -> int:
  """
  Commit one review document's wake state and print the result as JSON.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); the document is committed in the checkout that
      directory sits in.

  Returns:
    Exit code: `0` on success (including the clean no-op), `2` when `git status` fails, when a `--history` line
    cannot be landed, when the file does not exist or the subject is empty.
  """
  # the CLI surface: one document, its subject, and the extra paths the wake also landed
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-review commit-doc")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--subject", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--also", action = "append", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--history", action = "append", default = None)
  args = parser.parse_args(argv)

  # `file` resolves against the root of the checkout `--repo`, `$LAZY_REPO_ROOT` or the cwd sits in, unless it is
  # already absolute
  repo = _review_locator.query_repo_root(args.repo)
  file_path = (repo / args.file).resolve()

  # guard: a missing document is the caller's error — nothing to commit and nothing to create
  if not file_path.is_file():
    sys.stderr.write(f"file not found: {file_path}\n")
    return 2

  # guard: a commit needs a subject — an empty one would land an unreadable history line
  if not args.subject.strip():
    # waiver: one-shot CLI error string, not a domain key
    sys.stderr.write("empty --subject\n")
    return 2

  # land the commit and print its summary — that one line is the CLI's whole contract
  try:
    result = commit_doc(
        repo, file_path, args.subject,
        extra_paths = tuple(args.also or ()), history = tuple(args.history or ()),
    )
  # a history line could not be landed (no core CLI, or the verb refused it) — nothing was
  # committed, so surface the reason and exit 2
  except RuntimeError as exc:
    sys.stderr.write(f"{exc}\n")
    return 2
  print(json.dumps(result))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
