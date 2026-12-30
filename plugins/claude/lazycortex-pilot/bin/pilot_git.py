"""
Commits a worker of this plugin makes: exactly the named paths, under a bot identity, never the operator's staging.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_errors  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_icons  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from pilot_process import TerminationHold  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The entry a repository, a worktree or a submodule carries at its top level.
_GIT_ENTRY = ".git"

# The failure raised when git cannot name the top level of a repository whose `.git` is in sight.
_LOOKUP_FAILED = "git cannot name the top level of the repository holding {folder}"


def find_repo_top(cwd: Path) -> Path | None:
  """
  Find the top-level folder of the git repository that holds a folder.

  Guarantees:
    - A result of `None` is given only when no `.git` entry exists at the folder or above it, so a caller that
      skips its commit on `None` skips it only where no repository exists.
    - Wherever a `.git` entry is in sight, a lookup git cannot answer — a refused ownership check, git unable to
      run, or git naming no folder — raises `OSError`, never answers `None`.

  Args:
    cwd: The folder the lookup starts from.

  Returns:
    The repository's top-level folder, a linked worktree's own root inside one; `None` when no `.git` entry is at
    the folder or above it.

  Raises:
    OSError: If git cannot name the top level while a `.git` entry is in sight.
  """

  # Contract:
  # The answer `None` is given only when no `.git` entry exists at the folder or above it, so a caller that skips
  # its commit on `None` skips it only where no repository exists.

  # Contract:
  # Wherever a `.git` entry is in sight, a lookup git cannot answer — a refused ownership check, git unable to
  # run, or git naming no folder — MUST raise `OSError`, never answer `None`.

  # a folder that does not exist yet is looked up from its nearest existing ancestor, so a missing folder is never
  # mistaken for a missing git
  folder = next(( candidate for candidate in ( cwd, *cwd.parents ) if candidate.is_dir() ), cwd)

  # the top level the shared locator names for the folder
  top = pilot_locator.find_checkout_toplevel(folder)

  # guard: no `.git` in sight at or above the folder — the silent answer
  if top is None and not _is_inside_git_dir(cwd):
    return None

  # guard: a `.git` in sight that git cannot answer for is git's own failure and the caller's too
  if top is None:
    raise OSError(_LOOKUP_FAILED.format(folder = folder))
  return top


def _is_inside_git_dir(cwd: Path) -> bool:
  """
  Report whether a `.git` entry exists at a folder or above it.

  Args:
    cwd: The folder the search starts from.

  Returns:
    True when the folder or any of its ancestors carries a `.git` directory or file.
  """
  # a `.git` entry — a directory, or the file a worktree or a submodule carries — at the folder or above it
  return pilot_locator.find_nearest_dir(cwd, _GIT_ENTRY) is not None


def repo_root(cwd: Path) -> Path:
  """
  Resolve the git repo root, falling back to `cwd`.

  Args:
    cwd: The directory the lookup starts from.

  Returns:
    The repository top-level `Path`, or `cwd` when the folder is in no git repository.

  Raises:
    OSError: If git cannot name the top level while a `.git` entry is in sight.
  """
  top = find_repo_top(cwd)

  # guard: not a git repo — the folder answers for itself; a git failure inside a repository raised above, so the
  # folder itself is never mistaken for the repository root
  if top is None:
    return cwd
  return top


def _register_paths(repo: Path, paths: Iterable[Path | str]) -> tuple[list[str], list[str]]:
  """
  Select the paths a pathspec commit can carry and report which of them this call registered.

  Notes:
    - A path that is untracked and gone from disk is dropped.
    - Every other untracked path is registered with `git add -N`, which stages no content.

  Args:
    repo: The repository root the paths are resolved against.
    paths: The candidate paths, repo-relative or absolute.

  Returns:
    The kept paths as strings, in the caller's spelling and order, and the subset of them this call registered
    as intent-to-add.

  Raises:
    subprocess.CalledProcessError: If registering a new file with `git add -N` fails; the intent-to-add entries
      this call already made are reset first.
    OSError: If git cannot be run for the registration; the entries already made are reset first.
  """
  # the paths that may join a pathspec commit, each kept in the caller's own spelling, and the
  # brand-new ones among them this call registered
  kept: list[str] = []
  registered: list[str] = []
  for path in paths:
    tracked = subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", str(path)],
        cwd = str(repo), capture_output = True, check = False,
    ).returncode == 0

    # guard: a path gone from the worktree and unknown to git has nothing to commit
    if not (repo / path).exists() and not tracked:
      continue

    # a brand-new file is registered as intent-to-add, which stages none of its content, so the
    # pathspec commit can name it at all; a registration that fails takes back the entries this call
    # already made, so the shared index is left as it was found
    if not tracked:
      try:
        subprocess.run(
            ["git", "add", "-N", "--", str(path)], cwd = str(repo), check = True, capture_output = True,
        )
      except (subprocess.CalledProcessError, OSError):
        if registered:
          subprocess.run(
              ["git", "reset", "-q", "--", *registered], cwd = str(repo), check = False, capture_output = True,
          )
        raise
      registered.append(str(path))
    kept.append(str(path))
  return kept, registered


def commit_exact(repo: Path, paths: Iterable[Path | str], *, author_name: str | None, author_email: str | None,
                 subject: str) -> None:
  """
  Commit exactly the committable subset of `paths` under the given author identity.

  Guarantees:
    - The operator's staged entries stay staged and out of the commit.
    - A rejected commit, or a failed registration of a new file, resets exactly the intent-to-add entries this
      call registered, leaving the shared git index as it was found.
    - No commit is made when no path is committable, so an empty pathspec never commits the whole index.

  Notes:
    - Commit signing is off for this commit.
    - Brand-new files among `paths` are registered as intent-to-add, which stages no content.
    - An identity half given as None keeps the ambient git identity for that half.

  Args:
    repo: The repository root.
    paths: The candidate paths; those that are untracked and gone from disk drop out.
    author_name: The `user.name` the commit lands under, or None for the ambient one.
    author_email: The `user.email` the commit lands under, or None for the ambient one.
    subject: The commit subject.

  Raises:
    subprocess.CalledProcessError: If the commit fails, or registering a new file fails.
    OSError: If git cannot be run for the registration.
  """

  # Contract:
  # The operator's staged entries MUST stay staged and out of the commit;
  # the commit carries the named paths and nothing else.

  # Contract:
  # A rejected commit, or a failed registration of a new file, resets exactly the intent-to-add entries
  # this call registered and leaves the shared git index as it was found;
  # the failure is re-raised unchanged.

  # Contract:
  # When no path is committable, NO commit is made;
  # an empty pathspec NEVER falls through to committing the whole index.

  # the pathspec the commit carries, new files registered and vanished strangers dropped
  pathspec, registered = _register_paths(repo, paths)

  # guard: an empty pathspec would commit the whole shared index, the operator's staging included
  if not pathspec:
    return

  # a pathspec commit takes these paths' worktree content and nothing else from the index; the
  # operator's staged entries stay staged, and git itself rolls the index back on a rejection
  try:
    subprocess.run(
        [
            "git",
            *_identity_config(author_name, author_email),
            "-c", "commit.gpgsign=false",
            "commit", "-q", "-m", subject, "--", *pathspec,
        ],
        cwd = str(repo), check = True, capture_output = True,
    )

  # a rejected commit takes back the intent-to-add entries this call made, so the index is left
  # exactly as found; the failure itself is re-raised as it arrived
  except subprocess.CalledProcessError:
    if registered:
      subprocess.run(
          ["git", "reset", "-q", "--", *registered], cwd = str(repo), check = False, capture_output = True,
      )
    raise


def _identity_config(author_name: str | None, author_email: str | None) -> list[str]:
  """
  Build the per-command git config flags that pin a commit's identity.

  Args:
    author_name: The `user.name` to pin, or None to keep the ambient one.
    author_email: The `user.email` to pin, or None to keep the ambient one.

  Returns:
    The `-c user.*` flag pairs for the values given; empty when both are None.
  """
  # each pinned value becomes one `-c` pair; an absent one leaves git's own identity in force
  flags: list[str] = []
  if author_name is not None:
    flags.extend([ "-c", f"user.name={author_name}" ])
  if author_email is not None:
    flags.extend([ "-c", f"user.email={author_email}" ])
  return flags


def _query_untracked_under(repo: Path, rel_paths: list[str]) -> list[str]:
  """
  List the untracked, non-ignored files inside the directories among `rel_paths`.

  Args:
    repo: The repository root.
    rel_paths: Repo-relative paths, some of which may be directories.

  Returns:
    The untracked files under those directories, repo-relative; empty when none is a directory.
  """
  dirs = [ path for path in rel_paths if (repo / path).is_dir() ]

  # guard: a pathspec of files alone names every file it carries already
  if not dirs:
    return []

  # a tracked directory's brand-new files are invisible to a pathspec commit until registered
  # the names are captured as bytes and decoded the way the file system spells them, so none is changed
  listed = subprocess.run(
      [ "git", "ls-files", "--others", "--exclude-standard", "-z", "--", *dirs ],
      cwd = str(repo), check = True, capture_output = True,
  )
  return [ entry for entry in os.fsdecode(listed.stdout).split("\0") if entry ]


def commit_paths_detail(repo: Path, paths: Iterable[Path | str], *,
                        subject: str,
                        author_name: str | None,
                        author_email: str | None,
                        repaint: bool = True,
                        deferred_write: tuple[Path, str] | None = None) -> tuple[bool, list[str], list[str]]:
  """
  Commit exactly `paths`, the icon repaint optionally folded in, and report what the commit carried.

  A directory among the paths carries every file under it, brand-new ones included.

  Guarantees:
    - No commit is made when `repo` is not a git repository or a path lies outside `repo`.
    - No commit is made when the paths hold no change against the last commit.
    - The operator's staged entries never ride along; the commit carries the named paths and nothing else.
    - An empty pathspec never commits the whole index.
    - A repaint failure never raises and is reported to the error ledger; a later repaint that runs without failing
      closes that incident.
    - The path of a `deferred_write` always joins the commit set, so the write is carried by the commit and never
      left behind as a dirty path.
    - Any exception raised before the commit landed, a git failure, any other error or an interrupt alike, puts
      every note the call rewrote and the `deferred_write` path back to the bytes they held before, removes the
      deferred path again if it did not exist, and is re-raised unchanged; nothing the call wrote is left
      uncommitted.
    - A repainted note gets back the bytes the caller had written into it, and those stay the caller's to put back.
    - A SIGTERM arriving during the status query or the commit lets the commit land and raises `WorkerTerminated`
      after it; when the commit already landed, nothing is taken back, neither the deferred write nor the repaint.

  Notes:
    - New files under the paths are registered as intent-to-add only, which stages no content.
    - A `deferred_write` lands after the repaint, so a process death during the repaint leaves the previously
      committed file untouched.

  Args:
    repo: The repository root.
    paths: The paths to commit, absolute or repo-relative; a directory carries every file under it.
    subject: The commit subject.
    author_name: The `user.name` the commit lands under, or None for the ambient identity.
    author_email: The `user.email` the commit lands under, or None for the ambient identity.
    repaint: Whether the icon repaint of the markdown paths joins the commit.
    deferred_write: An optional `(path, text)` written after the repaint; its path always joins the commit set.

  Returns:
    Whether a commit was made, the repo-relative paths of its pathspec, a directory named as itself, and the
    repainted paths among them.
    `(False, [], [])` only when there is truly no repository, a path lies outside `repo`, or nothing changed.

  Raises:
    subprocess.CalledProcessError: If the commit fails, registering a new file with `git add -N` fails, or git
      fails during the status query.
    OSError: If git cannot name the top level while a `.git` entry is in sight, so a lookup failure is never read
      as "no repository", if git cannot be run for the status query or the commit, or if a file the call reads or
      writes cannot be accessed, the `deferred_write` included.
    WorkerTerminated: If a SIGTERM arrived. One that arrives during the status query or the commit is raised after
      they finish, and a commit that landed stays, with the deferred write and the repaint carried by it.
    BaseException: Any other exception raised before the commit landed is re-raised unchanged.
  """

  # Contract:
  # The operator's staged entries MUST stay staged and out of the commit;
  # the commit carries the named paths and nothing else.

  # Contract:
  # An empty pathspec NEVER falls through to committing the whole index.

  # Contract:
  # When `repo` is not a git repository, or a named path lies outside `repo`, NO commit is made.

  # Contract:
  # When the paths hold no change against the last commit, NO commit is made.

  # Contract:
  # A failing icon repaint NEVER raises out of this call and is NEVER silent: the failure is reported
  # to the error ledger, and the commit proceeds without the repainted paths.
  # A later repaint that runs without failing closes that incident.

  # Contract:
  # The path of a `deferred_write` ALWAYS joins the commit set,
  # so the write is carried by the commit and never left behind as a dirty path.

  # Contract:
  # Any exception raised before the commit landed, the icon repaint and the `deferred_write` itself included,
  # a git failure, any other error or an interrupt alike, gives the deferred path back the bytes it held before
  # the write, or removes it again if it did not exist, and is re-raised unchanged;
  # nothing the call wrote is left uncommitted.

  # Contract:
  # The icon repaint's own rewrite of a note is taken back the same way when the commit does not land,
  # a rewrite by a repaint that stopped partway or did not report the note included: each such note
  # gets back the bytes it held before the repaint, which are the bytes the caller had written into it,
  # and those stay the caller's to put back.

  # Contract:
  # A SIGTERM arriving during the status query or the commit NEVER interrupts them; the commit lands and
  # `WorkerTerminated` is raised after it.
  # When the commit already landed, nothing is taken back: neither the deferred write nor the repaint is rolled
  # back, because the commit carries them.

  # the held-back write's own path joins the commit set, so the write it makes is always carried
  named = [ *paths, *( [ deferred_write[0] ] if deferred_write is not None else [] ) ]
  candidates = [ Path(path) if Path(path).is_absolute() else repo / path for path in named ]

  # guard: no git repository, or a path outside it, means nothing to commit into; a git failure inside a
  # repository raises from the lookup, so it is never read as "no repository"
  if find_repo_top(repo) is None or any(
      not path.resolve().is_relative_to(repo.resolve()) for path in candidates):
    return False, [], []

  # the repaint of the markdown paths rides the same commit so no second, foreign-identity commit follows
  rel_paths = list(dict.fromkeys(path.resolve().relative_to(repo.resolve()).as_posix() for path in candidates))
  notes = [ path for path in rel_paths if path.endswith(pilot_keys.MD_SUFFIX) ]

  # the bytes each note holds before the repaint, so a commit that does not land takes the repaint's own rewrite
  # back; what the caller wrote into the note is the caller's to put back
  unpainted = { path: ( repo / path ).read_bytes() for path in notes if repaint and ( repo / path ).is_file() }

  # the bytes the held-back write replaces, kept so a failure before the commit puts them back
  before: bytes | None = None
  if deferred_write is not None:
    before = deferred_write[0].read_bytes() if deferred_write[0].is_file() else None

  # whatever stops the call before a landed commit, the repaint included, leaves nothing written and uncommitted:
  # the held-back write and the repaint are taken back and the failure travels on as it arrived
  landed = False
  try:
    # a cosmetic step that rewrites the notes in place
    try:
      repainted = pilot_icons.repaint_paths_checked(repo, notes) if repaint and notes else []
    # waiver: best-effort boundary — a cosmetic repaint never gates the commit it rides with, so a failed one is
    # reported to the error ledger and drops the repainted paths only
    except (OSError, RuntimeError, ValueError) as error:
      # waiver: a stdlib exception carries no class_name accessor; its class name is the varying detail of the report
      pilot_errors.report_marked_warning(repo, cause = pilot_keys.PluginErrorCause.ICON_REPAINT_FAILED,
                                         incident = pilot_keys.PluginIncident.ICON_REPAINT,
                                         detail = f"{type(error).__name__}: {error}")
      repainted = []
    else:
      # a repaint that ran proves an earlier failed one cleared
      if repaint and notes:
        pilot_errors.resolve_marked(repo, pilot_keys.PluginIncident.ICON_REPAINT)
    all_paths = list(dict.fromkeys([ *rel_paths, *repainted ]))

    # guard: an empty pathspec would reach the whole tree
    if not all_paths:
      return False, [], []

    # the held-back write lands here, past the slow repaint step and one step away from the commit
    if deferred_write is not None:
      pilot_paths.write_text_atomic(deferred_write[0], deferred_write[1])

    # a termination asked for while git reads or writes the index waits for git to finish, so git is never killed
    # holding the index lock and a commit that started lands; the termination is raised right after
    with TerminationHold.hold():
      # what the paths carry against the last commit
      status = subprocess.run([ "git", "status", "--porcelain", "-z", "--", *all_paths ], cwd = str(repo),
                              check = True, capture_output = True)

      # guard: a run that changed no byte commits nothing
      if not status.stdout.strip():
        return False, [], []

      # the commit, under the given identity and these paths alone, the shared index left to the operator
      commit_exact(repo, [ *all_paths, *_query_untracked_under(repo, all_paths) ], author_name = author_name,
                   author_email = author_email, subject = subject)
      landed = True
  # waiver: the rollback boundary catches every exception on purpose, an interrupt included — the write must
  # never outlive a commit that did not land, and the exception is re-raised unchanged
  except BaseException:
    # guard: a termination held back until the commit landed takes nothing back, the commit carries the write
    if landed:
      raise
    for path, held in unpainted.items():
      # guard: a note nothing rewrote is left alone
      if ( repo / path ).is_file() and ( repo / path ).read_bytes() == held:
        continue
      restore_bytes(repo / path, held)
    if deferred_write is not None:
      restore_bytes(deferred_write[0], before)
    raise
  return True, all_paths, repainted


def restore_bytes(path: Path, before: bytes | None) -> None:
  """
  Put a file back to the state it had before a write.

  Args:
    path: The file to restore.
    before: The bytes the file held before the write, or None when it did not exist and is removed again.

  Raises:
    OSError: If the file cannot be written or removed.
  """
  # a file that did not exist is removed again; any other gets the bytes it held
  if before is None:
    path.unlink(missing_ok = True)
  else:
    path.write_bytes(before)


def commit_paths(repo: Path, paths: Iterable[Path | str], *,
                 subject: str,
                 author_name: str | None,
                 author_email: str | None,
                 repaint: bool = True,
                 deferred_write: tuple[Path, str] | None = None) -> bool:
  """
  Commit exactly `paths` under the given identity, the icon repaint optionally folded in.

  The bool form of `commit_paths_detail`, with the same guarantees.

  Args:
    repo: The repository root.
    paths: The paths to commit, absolute or repo-relative; a directory carries every file under it.
    subject: The commit subject.
    author_name: The `user.name` the commit lands under, or None for the ambient identity.
    author_email: The `user.email` the commit lands under, or None for the ambient identity.
    repaint: Whether the icon repaint of the markdown paths joins the commit.
    deferred_write: An optional `(path, text)` written after the repaint; its path always joins the commit set.

  Returns:
    True when a commit was made.

  Raises:
    subprocess.CalledProcessError: If the commit fails, registering a new file with `git add -N` fails, or git
      fails during the status query.
    OSError: If git cannot name the top level while a `.git` entry is in sight, so a lookup failure is never read
      as "no repository", if git cannot be run for the status query or the commit, or if a file the call reads or
      writes cannot be accessed, the `deferred_write` included.
    WorkerTerminated: If a SIGTERM arrived. One that arrives during the status query or the commit is raised after
      they finish, a commit that landed staying in place.
    BaseException: Any other exception raised before the commit landed is re-raised unchanged, once every note the
      call rewrote and the deferred path are put back.
  """
  return commit_paths_detail(
      repo, paths, subject = subject, author_name = author_name, author_email = author_email,
      repaint = repaint, deferred_write = deferred_write,
  )[0]
