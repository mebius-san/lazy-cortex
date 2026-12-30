"""
Halt-recovery verbs for the `lazycortex-core` CLI.

This module backs the `recover` subcommand family the `lazy-runtime.recover` skill and the
`lazy-runtime.doctor` agent call instead of embedding Python: the verbs read and clear the
halt, clean the working tree, and triage job bundles.

Every verb prints a one-word outcome or JSON to stdout and never raises a recovery error at
the caller: a `RecoverError` or a failed git command becomes an `error: ...` line (or the
`still-dirty: ...` line `resume` is documented to print) and a non-zero exit. The repository
root is the toplevel of the checkout that `--cwd`, else `LAZY_REPO_ROOT`, else the process working directory
sits in (the directory itself outside git).
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import queue_block  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import recover  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import HaltKey, HaltReason, IncidentKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class Verb:
  """
  Sub-verb name tokens of the `recover` subcommand, as spelled on the command line.

  Attributes:
    HALT: Print the halt block.
    CLEANUP: Apply a cleanup mode to the working tree.
    RESUME: Clear the halt block.
    REVERT: Restore tracked paths to `HEAD`.
    CLEAR_DEAD: Re-arm a dead job bundle for retry.
    PERMANENT_FAIL: Record a doctor diagnosis on a dead job bundle.
    REVERT_RETRY: Restore a dead job's dirty paths to `HEAD`, then re-arm the bundle for retry.
    DROP_STRAY_COPIES: Remove a job's byte-identical stray result copies from the repository's top-level `result/`.
    REVERT_REVIEW_LEFTOVERS: Restore the review documents an interrupted review step left half-written.
  """

  # Print the halt block.
  HALT = "halt"
  # Apply a cleanup mode to the working tree.
  CLEANUP = "cleanup"
  # Clear the halt block.
  RESUME = "resume"
  # Restore tracked paths to `HEAD`.
  REVERT = "revert"
  # Re-arm a dead job bundle for retry.
  CLEAR_DEAD = "clear-dead"
  # Record a doctor diagnosis on a dead job bundle.
  PERMANENT_FAIL = "permanent-fail"
  # Restore a dead job's dirty paths to `HEAD`, then re-arm the bundle for retry.
  REVERT_RETRY = "revert-retry"
  # Remove a job's byte-identical stray result copies from the repository's top-level `result/`.
  DROP_STRAY_COPIES = "drop-stray-copies"
  # Restore the review documents an interrupted review step left half-written.
  REVERT_REVIEW_LEFTOVERS = "revert-review-leftovers"



# ----------------------------------------------------------------------------------------
class Outcome:
  """
  One-word outcome tokens the `recover` verbs print on success, which callers branch on.

  Attributes:
    NOT_HALTED: `halt` found no halt block.
    CLEANED: `cleanup` applied its mode.
    RESUMED: `resume` cleared the halt block.
    REVERTED: `revert` restored every named path.
    CLEARED: `clear-dead` re-armed the bundle.
    MARKED: `permanent-fail` wrote the diagnosis.
    RETRIED: `revert-retry` restored every named path and re-armed the bundle.
    ERROR_PREFIX: Prefix of the line printed when a verb fails.
    STILL_DIRTY_PREFIX: Prefix of the line `resume` prints when the tree is still dirty.
  """

  # `halt` found no halt block.
  NOT_HALTED = "not_halted"
  # `cleanup` applied its mode.
  CLEANED = "cleaned"
  # `resume` cleared the halt block.
  RESUMED = "resumed"
  # `revert` restored every named path.
  REVERTED = "reverted"
  # `clear-dead` re-armed the bundle.
  CLEARED = "cleared"
  # `permanent-fail` wrote the diagnosis.
  MARKED = "marked"
  # `revert-retry` restored every named path and re-armed the bundle.
  RETRIED = "retried"
  # Prefix of the line printed when a verb fails.
  ERROR_PREFIX = "error: "
  # Prefix of the line `resume` prints when the tree is still dirty.
  STILL_DIRTY_PREFIX = "still-dirty: "



# ----------------------------------------------------------------------------------------
def _resolve_jdir(repo: Path, jdir: str) -> Path | None:
  """
  Resolve a job-bundle directory argument against the repository root.

  Args:
    repo: Absolute repository root.
    jdir: Job directory as the caller spelled it, absolute or repo-relative.

  Returns:
    The absolute job directory, or `None` when no directory exists there.
  """
  # a relative job dir is repo-relative, the shape the doctor's job listing spells it in
  path = Path(jdir) if Path(jdir).is_absolute() else repo / jdir

  # guard: the recover primitives touch files inside the bundle, so a missing dir must be refused here
  if not path.is_dir():
    return None

  # the primitives get an absolute path so a relative spelling never depends on the process cwd
  return path.resolve()


def _render_printable(text: str) -> str:
  """
  Render a text so that printing it can never fail on a character the output cannot encode.

  Args:
    text: The text to print, which may carry surrogate escapes of bytes that are not UTF-8.

  Returns:
    The text with every character UTF-8 cannot encode written as a backslash escape.
  """
  # waiver: stdlib codec and encode-error mode names, not domain constants
  return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _report_git_failure(error: subprocess.CalledProcessError) -> int:
  """
  Print a failed git command as one `error: ...` line carrying git's own message.

  Args:
    error: The failure of a git command, captured as text or as bytes.

  Returns:
    Process exit code 1.
  """
  # git's own stderr is the useful part of a failed command, whether it was captured as text or as bytes
  raw = error.stderr or ""
  # waiver: the standard bytes-decoding error policy name, not a domain key
  stderr = (raw.decode(errors = "replace") if isinstance(raw, bytes) else str(raw)).strip()

  # the command line may name a path whose bytes are not UTF-8, so the line is printed with escapes
  print(_render_printable(f"{Outcome.ERROR_PREFIX}{' '.join(error.cmd)} exited {error.returncode}: {stderr}"))
  return 1


def _build_parser() -> argparse.ArgumentParser:
  """
  Build the `recover` argument parser with one sub-parser per verb.

  Returns:
    The configured parser; each sub-parser sets `verb` to its name.
  """
  # the root parser carries only the repo-root override; every verb hangs off one sub-parser
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core recover")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature, not a domain key
  verbs = parser.add_subparsers(dest = "verb", required = True)

  # the read-only verbs take no arguments of their own
  # waiver: argparse CLI signature and help strings, not domain keys
  verbs.add_parser(Verb.HALT,
                   help = "print the halt block, or a dirty tree holding the queue, as JSON; else `not_halted`")
  # waiver: argparse CLI signature and help strings, not domain keys
  verbs.add_parser(Verb.RESUME, help = "clear the halt block; refuses while the tree is dirty")

  # cleanup mirrors the `recover.cleanup` signature: mode, message, paths and their shape
  # waiver: argparse CLI signature and help strings, not domain keys
  cleanup = verbs.add_parser(Verb.CLEANUP, help = "apply a cleanup mode to the working tree")
  # waiver: argparse CLI signature, not a domain key
  cleanup.add_argument("mode", choices = sorted(recover.VALID_MODES))
  # waiver: argparse CLI signature and help strings, not domain keys
  cleanup.add_argument("--message", default = None, help = "commit message (commit mode)")
  # waiver: argparse CLI signature and help strings, not domain keys
  cleanup.add_argument("--path", action = "append", default = [], help = "commit only this path (repeatable)")
  # waiver: argparse CLI signature and help strings, not domain keys
  cleanup.add_argument("--porcelain", action = "store_true",
                       help = "--path values are `git status --porcelain` lines")

  # revert takes the tracked paths to restore
  # waiver: argparse CLI signature and help strings, not domain keys
  revert = verbs.add_parser(Verb.REVERT, help = "restore tracked paths to HEAD")
  # waiver: argparse CLI signature, not a domain key
  revert.add_argument("path", nargs = "+")

  # revert-retry takes the bundle first, then the paths its failed run left dirty
  # waiver: argparse CLI signature and help strings, not domain keys
  revert_retry = verbs.add_parser(Verb.REVERT_RETRY, help = "restore a dead job's paths to HEAD and re-arm it")
  # waiver: argparse CLI signature and help strings, not domain keys
  revert_retry.add_argument("--remove-untracked", action = "store_true",
                            help = "delete named untracked paths inside the job's own scope")
  # waiver: argparse CLI signature, not a domain key
  revert_retry.add_argument("jdir")
  # waiver: argparse CLI signature, not a domain key
  revert_retry.add_argument("path", nargs = "+")

  # drop-stray-copies takes only the bundle whose result files the copies are compared against
  # waiver: argparse CLI signature and help strings, not domain keys
  drop_stray = verbs.add_parser(Verb.DROP_STRAY_COPIES,
                                help = "remove byte-identical copies of a job's result files from top-level result/")
  # waiver: argparse CLI signature, not a domain key
  drop_stray.add_argument("jdir")

  # revert-review-leftovers judges every dirty path itself, so it takes none
  # waiver: argparse CLI signature and help strings, not domain keys
  verbs.add_parser(Verb.REVERT_REVIEW_LEFTOVERS,
                   help = "restore review documents an interrupted review step left half-written")

  # the job-bundle verbs take the bundle directory, permanent-fail also the diagnosis
  # waiver: argparse CLI signature and help strings, not domain keys
  clear_dead = verbs.add_parser(Verb.CLEAR_DEAD, help = "re-arm a dead job bundle for retry")
  # waiver: argparse CLI signature, not a domain key
  clear_dead.add_argument("jdir")
  # waiver: argparse CLI signature and help strings, not domain keys
  permanent_fail = verbs.add_parser(Verb.PERMANENT_FAIL, help = "record a doctor diagnosis on a dead bundle")
  # waiver: argparse CLI signature, not a domain key
  permanent_fail.add_argument("jdir")
  # waiver: argparse CLI signature and help strings, not domain keys
  permanent_fail.add_argument("--diagnosis", required = True, help = "diagnosis as a JSON object")

  # every verb is registered, so the caller can parse a complete command line
  return parser


def _run_job_verb(repo: Path, args: argparse.Namespace) -> int:
  """
  Run `clear-dead` or `permanent-fail` against one job bundle.

  Args:
    repo: Absolute repository root.
    args: Parsed arguments carrying `verb`, `jdir`, and (for permanent-fail) `diagnosis`.

  Returns:
    Process exit code: 0 on success, 1 on a missing bundle or a malformed diagnosis.
  """
  # guard: no bundle at the path — nothing to re-arm or diagnose, and a typo never creates a stray one
  if (jdir := _resolve_jdir(repo, args.jdir)) is None:
    print(f"{Outcome.ERROR_PREFIX}no job directory at {args.jdir!r}")
    return 1

  # clear-dead needs nothing beyond the bundle itself, so it is re-armed and done here
  if args.verb == Verb.CLEAR_DEAD:
    recover.clear_dead_job(jdir)
    print(Outcome.CLEARED)
    return 0

  # permanent-fail: the diagnosis must parse as a mapping before anything is written
  try:
    diagnosis = json.loads(args.diagnosis)
  except json.JSONDecodeError as error:
    print(f"{Outcome.ERROR_PREFIX}--diagnosis parse: {error}")
    return 1

  # guard: the diagnosis file is read back as a mapping by the doctor
  if not isinstance(diagnosis, dict):
    print(f"{Outcome.ERROR_PREFIX}--diagnosis must be a JSON object")
    return 1

  # record the diagnosis beside the bundle and report the outcome word
  recover.permanent_fail(jdir, diagnosis)
  print(Outcome.MARKED)
  return 0


def _run_revert_retry(repo: Path, args: argparse.Namespace) -> int:
  """
  Run `revert-retry` against one job bundle.

  A refusal or git failure is printed as one `error: ...` line, and paths the revert did not settle as
  `error: still-dirty: ...`, each reported through a non-zero exit code instead of raising.

  Args:
    repo: Absolute repository root.
    args: Parsed arguments carrying `jdir`, `path`, and `remove_untracked`.

  Returns:
    Process exit code: 0 when the paths are restored and the bundle re-armed, 1 on a missing bundle, a
    refusal, a git failure, or a path that is still dirty.
  """
  # guard: no bundle at the path — nothing to re-arm, and nothing is reverted on its behalf
  if (jdir := _resolve_jdir(repo, args.jdir)) is None:
    print(f"{Outcome.ERROR_PREFIX}no job directory at {args.jdir!r}")
    return 1

  # every refusal and git failure becomes one printed line, never a traceback
  try:
    dirty = recover.revert_and_retry(repo, jdir, args.path, remove_untracked = args.remove_untracked)
  except recover.RecoverError as error:
    print(_render_printable(f"{Outcome.ERROR_PREFIX}{error}"))
    return 1
  except subprocess.CalledProcessError as error:
    return _report_git_failure(error)

  # a path the revert did not settle keeps the job dead; the names are only shown here, so a byte
  # that is not UTF-8 is rendered as a replacement character instead of failing the print
  if dirty:
    # waiver: stdlib codec and decode-error mode names, not domain constants
    shown = " ".join(dirty).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    print(f"{Outcome.ERROR_PREFIX}{Outcome.STILL_DIRTY_PREFIX}{shown}")
    return 1

  # the paths are back at HEAD and the bundle is armed again
  print(Outcome.RETRIED)
  return 0


def _run_drop_stray_copies(repo: Path, args: argparse.Namespace) -> int:
  """
  Run `drop-stray-copies` against one job bundle and print the removed paths as a JSON array.

  Args:
    repo: Absolute repository root.
    args: Parsed arguments carrying `jdir`.

  Returns:
    Process exit code: 0 when the comparison ran, whether or not anything was removed; 1 on a missing bundle, a
    git failure, or a filesystem failure.
  """
  # guard: no bundle at the path — there are no originals to compare the copies against
  if (jdir := _resolve_jdir(repo, args.jdir)) is None:
    print(f"{Outcome.ERROR_PREFIX}no job directory at {args.jdir!r}")
    return 1

  # the removed list is the whole answer, empty included; a git or filesystem failure becomes output that
  # starts with an `error:` line, never a traceback
  try:
    print(json.dumps(recover.delete_stray_result_copies(repo, jdir)))
  except subprocess.CalledProcessError as error:
    return _report_git_failure(error)
  except OSError as error:
    print(f"{Outcome.ERROR_PREFIX}{error}")
    return 1
  return 0


def _run_revert_review_leftovers(repo: Path) -> int:
  """
  Run `revert-review-leftovers` and print the restored paths as a JSON array.

  Args:
    repo: Absolute repository root.

  Returns:
    Process exit code: 0 when the tree was judged, whether or not anything was restored; 1 on a refused restore or a
    git failure.
  """
  # the restored list is the whole answer, empty included; a git failure becomes an `error:` line
  try:
    print(json.dumps(recover.revert_review_leftovers(repo)))
  except recover.RecoverError as error:
    print(_render_printable(f"{Outcome.ERROR_PREFIX}{error}"))
    return 1
  except subprocess.CalledProcessError as error:
    return _report_git_failure(error)
  return 0


def _run_tree_verb(repo: Path, args: argparse.Namespace) -> int:
  """
  Run `cleanup`, `revert`, or `resume` — the verbs that act on the working tree or the halt.

  A recovery or git failure is printed as one `error: ...` line (`still-dirty: ...` for `resume`)
  and reported through a non-zero exit code instead of raising.

  Args:
    repo: Absolute repository root.
    args: Parsed arguments carrying `verb` and that verb's own options.

  Returns:
    Process exit code: 0 on success, 1 when recovery refuses or a git command fails.
  """

  # every verb here surfaces a recovery or git failure as one printed line, never a traceback
  try:
    # cleanup hands its mode, message, and path shape straight through to the primitive
    if args.verb == Verb.CLEANUP:
      recover.cleanup(repo, args.mode, args.message, paths = args.path, porcelain = args.porcelain)
      print(Outcome.CLEANED)
    # revert restores the named tracked paths
    elif args.verb == Verb.REVERT:
      recover.revert_files(repo, args.path)
      print(Outcome.REVERTED)
    # resume is the only verb left, and the primitive refuses it while the tree is dirty
    else:
      recover.resume(repo)
      print(Outcome.RESUMED)
  except recover.RecoverError as error:
    # the refusal may list dirty paths, which are only shown here, so a byte that is not UTF-8 is
    # rendered as a replacement character instead of failing the print
    # waiver: stdlib codec and decode-error mode names, not domain constants
    shown = str(error).encode("utf-8", "surrogateescape").decode("utf-8", "replace")

    # resume keeps its documented `still-dirty:` prefix so the skill's branch stays readable
    print(f"{Outcome.STILL_DIRTY_PREFIX if args.verb == Verb.RESUME else Outcome.ERROR_PREFIX}{shown}")
    return 1
  except subprocess.CalledProcessError as error:
    return _report_git_failure(error)

  # the outcome word was printed by the verb's own branch
  return 0


def cmd_recover(argv: list[str]) -> int:
  """
  Run one `recover` verb and print its outcome.

  Each verb prints a one-word outcome or JSON; a recovery or git failure prints `error: <reason>`. A git failure
  and a `revert-retry` refusal carry a backslash escape for every character that cannot be encoded; a refusal of
  `cleanup`, `revert` or `resume`, and the still-dirty paths of `revert-retry`, show a byte that is not UTF-8 as
  a replacement character.

  The `halt` verb also prints JSON, carrying `halted: false`, when no halt stands but a dirty working tree holds
  queued jobs back.

  Guarantees:
    - For the `cleanup`, `revert`, and `resume` verbs, a recovery or git failure never escapes as an
      exception: it becomes one printed `error: ...` line (`still-dirty: ...` for `resume`) and a non-zero
      exit code.
    - On success the `drop-stray-copies` verb prints exactly one JSON array of the removed repository-relative
      paths, an empty array when nothing matched, and exits 0; on failure the output starts with an `error: `
      line and the exit code is 1.
    - On success the `revert-review-leftovers` verb prints exactly one JSON array of the restored
      repository-relative paths, an empty array when nothing matched, and exits 0; on a git failure the output
      starts with an `error: ` line and the exit code is 1.
    - When no halt stands and a dirty tree holds queued jobs back, the `halt` verb prints one JSON object with
      `halted` set to false, `reason`, `dirty_paths`, `waiting_jobs`, and null `triggered_by`, `expert` and
      `job_id`; it prints `not_halted` only when no halt stands and no such job is held back.

  Args:
    argv: Argument vector after the `recover` subcommand name.

  Returns:
    Process exit code: 0 on success, 1 on a recovery / git failure, a missing job directory,
    a `permanent-fail` diagnosis that does not parse as a JSON object, or a `drop-stray-copies` failure to
    remove a copy or a directory, which prints one `error: <reason>` line.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """

  # Contract:
  # For the `cleanup`, `revert`, and `resume` verbs, a recovery or git failure MUST NEVER escape as an
  # exception: it becomes one printed `error: ...` line (`still-dirty: ...` for `resume`) and a non-zero
  # exit code, which the recover skill and the doctor agent branch on.

  # Contract:
  # On success the `drop-stray-copies` verb prints exactly one JSON array of the removed repository-relative
  # paths, an empty array when nothing matched, and exits 0; the doctor agent parses that array and branches
  # on empty versus non-empty. On failure the output starts with an `error: ` line and the exit code is 1.

  # Contract:
  # On success the `revert-review-leftovers` verb prints exactly one JSON array of the restored
  # repository-relative paths, an empty array when nothing matched, and exits 0; the doctor agent parses that
  # array and branches on empty versus non-empty. On a git failure the output starts with an `error: ` line and
  # the exit code is 1.

  # Contract:
  # When no halt stands and a dirty tree holds queued jobs back, the `halt` verb MUST print one JSON object with
  # `halted` set to false, `reason`, `dirty_paths`, `waiting_jobs`, and null `triggered_by`, `expert` and
  # `job_id`; the recover skill parses it. `not_halted` is printed ONLY when no halt stands and no such job is
  # held back.

  args = _build_parser().parse_args(argv)
  repo = query_repo_root(args.cwd)

  # halt is read-only: it prints the block the skill branches on and is done before any verb acts
  if args.verb == Verb.HALT:
    halt = recover.read_halt(repo)

    # a dirty tree with no halt holds the queue all the same, so it is reported in the shape of a halt
    if halt is None and (block := queue_block.find_block(repo)) is not None:
      halt = {
        # waiver: fields of this verb's own report, not reusable domain keys
        "halted": False, HaltKey.REASON: HaltReason.UNCOMMITTED_CHANGES, HaltKey.DIRTY_PATHS: block.dirty_paths,
        # waiver: field of this verb's own report, not a reusable domain key
        "waiting_jobs": block.waiting_jobs, HaltKey.TRIGGERED_BY: None, IncidentKey.EXPERT: None,
        IncidentKey.JOB_ID: None,
      }
    print(Outcome.NOT_HALTED if halt is None else json.dumps(halt, indent = 2))
    return 0

  # the remaining verbs split by what they act on: a job bundle, or the tree and halt state
  if args.verb in (Verb.CLEAR_DEAD, Verb.PERMANENT_FAIL):
    return _run_job_verb(repo, args)
  if args.verb == Verb.REVERT_RETRY:
    return _run_revert_retry(repo, args)
  if args.verb == Verb.DROP_STRAY_COPIES:
    return _run_drop_stray_copies(repo, args)
  if args.verb == Verb.REVERT_REVIEW_LEFTOVERS:
    return _run_revert_review_leftovers(repo)
  return _run_tree_verb(repo, args)
