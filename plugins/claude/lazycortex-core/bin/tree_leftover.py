from __future__ import annotations

# standard library imports (block 4)
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

# local project imports (block 6)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import commit_guard  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from install_cli import evaluate_run_here  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_daemon import UNREADABLE_TREE_LINE, check_working_tree  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rights_commits import find_checkout_rights_file  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from worktree_tasks import WorktreeTaskManager  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# ----------------------------------------------------------------------------------------
class TreeLeftoverError(Exception):
  """
  Failure to keep a dead job's uncommitted edit as a patch or to take it off the tree.
  """


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class LeftoverOutcome:
  """
  What became of the uncommitted edit a dead job left on the shared checkout.

  Attributes:
    patch: The file that keeps the edit; None when none was written.
    files: The repository-relative paths the patch holds, sorted.
    error: Why the tree was not cleaned; None when it was.
    dirty: The dirty lines still on the tree; None when the tree is clean.
  """

  # The file that keeps the edit; None when none was written.
  patch: Path | None
  # The repository-relative paths the patch holds, sorted.
  files: list[str]
  # Why the tree was not cleaned; None when it was.
  error: str | None
  # The dirty lines still on the tree; None when the tree is clean.
  dirty: list[str] | None


# ----------------------------------------------------------------------------------------
class TreeLeftover:
  """
  The uncommitted edit a dead job left on the shared checkout.
  """

  # The commit the edit is measured against.
  _HEAD = "HEAD"
  # The file git reads its per-directory ignore rules from.
  _IGNORE_FILE = ".gitignore"
  # The options that keep the operator's git configuration from changing the shape of a patch.
  _DIFF_OPTIONS = (
    "--cached", "--binary", "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color", "--src-prefix=a/",
    "--dst-prefix=b/",
  )

  def __init__(self, repo: Path, jdir: Path) -> None:
    """
    Bind the edit to its checkout and to the job that left it.

    Args:
      repo: Repository root the job ran in.
      jdir: The dead job's bundle directory, where the patch is kept.
    """
    # the checkout the edit stands on
    self._repo = repo

    # the bundle that receives the patch
    self._jdir = jdir

  def put_away(self, patch_path: Path) -> LeftoverOutcome | None:
    """
    Keep the edit as a patch in the job's bundle and return the tree to its last commit.

    Guarantees:
      - The tree is changed only after the patch is on disk and was proven to rebuild the very same tree from the
        last commit; when that proof fails, every file and the index stay byte for byte as they were.
      - The tree is never changed when the checkout is not the one `daemon.run_here` names, or while a session of
        the job may still be running.
      - An untracked file that git ignores by rules the edit did not change is never removed or altered, unless a
        committed path has to return to its place; such a file is kept in the patch.
      - While the last commit or the index tracks a file rights are read from, NOTHING is deleted or restored; the
        outcome says why.

    Notes:
      - Writes the patch and discards every uncommitted change of the checkout, staged ones included.
      - The patch holds each file as git would commit it from the disk; a staged version the job itself overwrote
        is not kept.

    Args:
      patch_path: Preferred file for the patch; a taken name sends the patch to the next free numbered sibling.

    Returns:
      What became of the edit; None when the tree carries none.
    """

    # Contract:
    # The tree is changed ONLY after the patch is on disk and was proven to rebuild the very same tree from the
    # last commit. When that proof fails, every file and the index stay byte for byte as they were.

    # Contract:
    # The tree is NEVER changed when the checkout is not the one `daemon.run_here` names, or while a session of
    # the job may still be running.

    # Contract:
    # An untracked file that git ignores by rules the edit did not change is NEVER removed or altered, unless a
    # committed path has to return to its place; such a file MUST be kept in the patch.

    # Contract:
    # While the last commit or the index tracks a file rights are read from, NOTHING is deleted or restored; the
    # outcome says why.

    # Domain(runtime.job-execution):
    # # A dead job's unfinished edit is put away, not left on the tree
    # A job that dies in the middle of an edit on the shared checkout leaves uncommitted work that would stop every
    # job queued behind it. The runtime keeps that work as a patch in the job's own folder and returns the checkout
    # to its last commit, so the queue goes on and the work stays at hand. A job isolated in a working copy of its
    # own, or one sent to triage a stuck queue, does not answer for the shared checkout, and a halt already
    # standing over uncommitted changes leaves them to the operator. The patch takes every uncommitted change of
    # the checkout, with each file as it stands on disk when the patch is made; files that version control ignores
    # stay where they are. This happens only in the checkout that is authorized to run the daemon, because in any
    # other one the uncommitted work may be the operator's own. When the patch cannot be written and proven
    # complete, or a session of the job may still be writing, the checkout is not touched. Work that stays on the
    # checkout, for whatever reason, stops the queue openly under a halt that names the reason and the files,
    # unless an earlier halt already holds the queue and keeps its own account.

    # guard: a clean tree carries no edit
    if (dirty := check_working_tree(self._repo)) is None:
      return None

    # whatever keeps the edit from being put away leaves the tree alone and becomes the reason
    patch: Path | None = None
    files: list[str] = []
    try:
      self._check_allowed(dirty)
      self._check_rights()
      content, files = self._capture()
      doomed = self._plan_removal(files)
      patch = self._write(patch_path, content)
      self._clean(doomed)
    except (TreeLeftoverError, OSError, ValueError, subprocess.CalledProcessError) as error:
      return LeftoverOutcome(patch, files if patch else [], str(error), check_working_tree(self._repo))

    # what git could not take off, such as a nested repository, still stands on the tree
    if (dirty := check_working_tree(self._repo)) is not None:
      # waiver: operator-facing sentence, not a domain constant
      return LeftoverOutcome(patch, files, "the tree is still dirty after the edit was put away", dirty)
    return LeftoverOutcome(patch, files, None, None)

  def _check_allowed(self, dirty: list[str]) -> None:
    """
    Refuse to touch a tree whose edit is not proven to be the runtime's own to put away.

    Args:
      dirty: The dirty lines read from the tree.

    Raises:
      TreeLeftoverError: When the tree could not be read, the checkout is not the daemon's, a session of the job may
        still be running, or the job's bundle is not ignored by git.
    """
    # guard: a tree git could not read cannot be kept either
    if dirty == [ UNREADABLE_TREE_LINE ]:
      raise TreeLeftoverError("no patch, the tree cannot be read")

    # guard: elsewhere the uncommitted work may be the operator's own
    # waiver: outcome token of the gate check, not a reusable domain key
    if (gate := evaluate_run_here(self._repo)) != "run-here":
      raise TreeLeftoverError(f"no patch, daemon.run_here is {gate}")

    # guard: a session that may still write would change the tree under the patch
    if commit_guard.find_spawn_pids(self._jdir) != []:
      raise TreeLeftoverError("no patch, a session of the job may still run")

    # guard: a bundle git does not ignore would itself be swept off the tree
    # waiver: git CLI vocabulary, not a domain constant
    ignored = subprocess.run([ "git", "check-ignore", "-q", str(self._jdir) ], cwd = str(self._repo),
                             capture_output = True, check = False)
    if ignored.returncode != 0:
      raise TreeLeftoverError("no patch, git does not ignore the job folder")

  def _capture(self) -> tuple[bytes, list[str]]:
    """
    Read the edit as one patch against the last commit and prove that the patch rebuilds it.

    Returns:
      The patch and the sorted repository-relative paths it holds.

    Raises:
      TreeLeftoverError: When git fails or the patch does not rebuild the same tree.
    """
    # both indexes are scratch files, so the checkout's own index is never written
    with tempfile.TemporaryDirectory() as scratch:
      # waiver: scratch file names, not domain constants
      edited, rebuilt = Path(scratch) / "edited", Path(scratch) / "rebuilt"

      # the edit starts from a copy of the checkout's index, which alone knows an ignored file added by force
      # waiver: git CLI vocabulary, not domain constants
      own_index = os.fsdecode(self._git("rev-parse", "--git-path", "index").rstrip(b"\n"))
      # the copy keeps the index's own time, by which git knows that a file rewritten in the same moment is suspect
      shutil.copy2(self._repo / own_index, edited)

      # git skips a change to a file marked as unchanged, yet a return to the last commit overwrites that file
      if marked := self._list_marked_unchanged(edited):
        # waiver: git CLI vocabulary, not domain constants
        self._git("update-index", "--no-assume-unchanged", "-z", "--stdin", index = edited,
                  stdin = b"\0".join(marked) + b"\0")

      # every change on the disk joins the edit
      # waiver: git CLI vocabulary, not domain constants
      self._git("add", "-A", index = edited)

      # a file only the edit itself hides from git would be swept off the tree unseen, so it joins the edit
      # waiver: scratch directory name, not a domain constant
      if hidden := self._list_hidden(edited, Path(scratch) / "rules"):
        # waiver: git CLI vocabulary, not domain constants
        self._git("update-index", "--add", "--replace", "-z", "--stdin", index = edited,
                  stdin = b"\0".join(hidden) + b"\0")

      # guard: git passes some files over in silence, such as one outside a sparse checkout, and would lose them
      # waiver: git CLI vocabulary and git's own environment variable, not domain constants
      missed = subprocess.run([ "git", "diff", "--no-ext-diff", "--name-only", "-z" ], cwd = str(self._repo),
                              env = { **os.environ, "GIT_INDEX_FILE": str(edited) }, capture_output = True,
                              check = False)
      if names := self._split_names(missed):
        # waiver: stdlib decode-error mode, not a domain constant
        raise TreeLeftoverError(f"no patch, git leaves a change out of it: {names[0].decode(errors = 'replace')}")

      # the patch is taken from the complete edit
      # waiver: git CLI vocabulary, not domain constants
      content = self._git("diff", *self._DIFF_OPTIONS, self._HEAD, index = edited)
      files = self._list_files(edited)

      # guard: a dirty tree whose edit git cannot express, such as changes inside a submodule, has no patch
      if not content:
        raise TreeLeftoverError("no patch, git shows no diff for the dirty paths")

      # the patch is applied to the last commit
      # waiver: git CLI vocabulary, not domain constants
      self._git("read-tree", self._HEAD, index = rebuilt)
      # waiver: git CLI vocabulary, not domain constants
      self._git("apply", "--cached", "--binary", "--whitespace=nowarn", index = rebuilt, stdin = content)

      # guard: that has to give the same tree the edit gives
      # waiver: git CLI vocabulary, not domain constants
      if self._git("write-tree", index = rebuilt) != self._git("write-tree", index = edited):
        raise TreeLeftoverError("no patch, it does not rebuild the edit")

    # the edit is proven kept once this patch is on disk
    return content, files

  def _list_marked_unchanged(self, index: Path) -> list[bytes]:
    """
    List the files whose changes git was told to overlook.

    Args:
      index: Index file to read.

    Returns:
      The repository-relative paths as git spells them.

    Raises:
      TreeLeftoverError: When git fails.
    """
    # waiver: git CLI vocabulary and git's own environment variable, not domain constants
    listing = subprocess.run([ "git", "ls-files", "-v", "-z" ], cwd = str(self._repo),
                             env = { **os.environ, "GIT_INDEX_FILE": str(index) }, capture_output = True,
                             check = False)

    # git puts a one-letter state and a space before every path, and the letter of a marked file is lowercase
    return [ entry[2:] for entry in self._split_names(listing) if entry[:1].islower() ]

  def _list_hidden(self, index: Path, rules: Path) -> list[bytes]:
    """
    List the ignored files that returning to the last commit would overwrite or delete.

    Notes:
      - Fills `rules` with the ignore files that stay in force once the edit is gone.

    Args:
      index: Index file that holds the edit so far.
      rules: Scratch directory to create.

    Returns:
      The repository-relative paths as git spells them: files standing where a committed path has to return, and
      files that only an ignore file changed by the edit hides.

    Raises:
      TreeLeftoverError: When git fails.
    """
    # a nested repository is listed with a trailing slash, and cleaning leaves it alone
    # waiver: git CLI vocabulary and git's own environment variable, not domain constants
    listing = subprocess.run([ "git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z" ],
                             cwd = str(self._repo), env = { **os.environ, "GIT_INDEX_FILE": str(index) },
                             capture_output = True, check = False)
    ignored = [ name for name in self._split_names(listing) if not name.endswith(b"/") ]
    committed = self._query_committed()

    # a file gives way when a committed path returns to its place, to a folder above it, or beneath it
    folders = { folder for name in committed for folder in self._list_folders(name) }
    in_the_way = {
      name for name in ignored
      if name in committed or name in folders or not committed.isdisjoint(self._list_folders(name))
    }

    # guard: the edit changes no ignore file, so only a file in the way of a committed one can be lost
    if not any(Path(name).name == self._IGNORE_FILE for name in self._list_files(index)):
      return sorted(in_the_way)

    # the ignore files that will be in force: the committed ones, and the ignored ones cleaning leaves in place
    for name in { *ignored, *committed }:
      rel = os.fsdecode(name)

      # guard: not an ignore file
      if Path(rel).name != self._IGNORE_FILE:
        continue

      # the rules keep the place they have in the checkout
      (rules / rel).parent.mkdir(parents = True, exist_ok = True)
      # waiver: git CLI vocabulary, not domain constants
      content = self._git("show", f"{self._HEAD}:{rel}") if name in committed else (self._repo / rel).read_bytes()
      (rules / rel).write_bytes(content)

    # the same paths are judged again by those rules alone
    rules.mkdir(exist_ok = True)
    # waiver: git CLI vocabulary, not domain constants
    git_dir = os.fsdecode(self._git("rev-parse", "--absolute-git-dir").rstrip(b"\n"))
    # waiver: git CLI vocabulary and git's own environment variables, not domain constants
    judged = subprocess.run([ "git", "check-ignore", "--no-index", "-z", "--stdin" ], cwd = str(rules),
                            env = { **os.environ, "GIT_DIR": git_dir, "GIT_WORK_TREE": str(rules) },
                            input = b"\0".join(ignored), capture_output = True, check = False)

    # guard: git answers 1 when it ignores none of them; anything above is a failure
    if judged.returncode > 1:
      raise TreeLeftoverError("no patch, git cannot judge the ignored files")

    # what those rules no longer ignore was hidden by the edit alone
    still_ignored = set(judged.stdout.split(b"\0"))
    return [ name for name in ignored if name in in_the_way or name not in still_ignored ]

  def _query_committed(self) -> set[bytes]:
    """
    Read the paths the last commit holds.

    Returns:
      The repository-relative paths as git spells them.

    Raises:
      TreeLeftoverError: When git fails.
    """
    # waiver: git CLI vocabulary, not domain constants
    listing = subprocess.run([ "git", "ls-tree", "-r", "--name-only", "-z", self._HEAD ], cwd = str(self._repo),
                             capture_output = True, check = False)
    return set(self._split_names(listing))

  def _plan_removal(self, files: list[str]) -> list[Path]:
    """
    Name the files that have to go, after proving that nothing else would be lost with them.

    Args:
      files: The repository-relative paths the patch holds.

    Returns:
      The files on disk that the last commit does not hold.

    Raises:
      TreeLeftoverError: When something the patch does not hold stands where a committed path has to return.
    """
    committed = self._query_committed()
    doomed = [ self._repo / name for name in files if os.fsencode(name) not in committed ]

    # guard: a nested repository is kept in a patch as a bare commit id, so its files would be lost
    if any(path.is_dir() and not path.is_symlink() for path in doomed):
      raise TreeLeftoverError("no patch, the edit holds a nested repository")

    # files are told apart by identity, because a disk may take two spellings of a name for one file
    kept = { self._read_identity(self._repo / name) for name in files if os.path.lexists(self._repo / name) }
    for name in files:
      # guard: only a committed path returns to the disk
      if os.fsencode(name) not in committed:
        continue

      # whatever has to give way for the path is in the patch, or the tree is left alone
      for path in self._list_blockers(name):
        # guard: this one is in the patch
        if self._read_identity(path) in kept:
          continue

        # the first one that is not names the reason
        # waiver: stdlib decode-error mode, not a domain constant
        shown = os.fsencode(path.relative_to(self._repo)).decode(errors = "replace")
        raise TreeLeftoverError(f"no patch, a file git does not show is in the way: {shown}")
    return doomed

  def _list_blockers(self, name: str) -> list[Path]:
    """
    List what stands on the disk where a committed path has to return.

    Args:
      name: Repository-relative path the last commit holds.

    Returns:
      The file or link standing in place of a folder above the path; else every file beneath a folder standing in
      place of the path itself; empty when nothing is in the way.

    Raises:
      OSError: When a folder cannot be read.
    """
    # a file or a link in place of a folder above the path blocks it whole
    for folder in self._list_folders(os.fsencode(name)):
      path = self._repo / os.fsdecode(folder)
      if path.is_symlink() or path.is_file():
        return [ path ]

    # guard: no folder stands in place of the path itself
    target = self._repo / name
    if target.is_symlink() or not target.is_dir():
      return []

    # a folder that cannot be read may hide a file, so it is an error rather than an empty one
    def _fail(error: OSError) -> None:
      raise error

    # a link to a folder is itself a file to lose
    found: list[Path] = []
    for root, folders, names in os.walk(target, onerror = _fail):
      base = Path(root)
      found.extend(base / entry for entry in names)
      found.extend(base / entry for entry in folders if (base / entry).is_symlink())
    return found

  @staticmethod
  def _read_identity(path: Path) -> tuple[int, int]:
    """
    Read what tells one file on the host from every other.

    Args:
      path: An existing file, link or folder.

    Returns:
      The device and the file's number on it.

    Raises:
      OSError: When the path cannot be read.
    """
    stat = path.lstat()
    return stat.st_dev, stat.st_ino

  @staticmethod
  def _list_folders(name: bytes) -> list[bytes]:
    """
    List the folders a repository path lies in.

    Args:
      name: Repository-relative path as git spells it.

    Returns:
      The folders' repository-relative paths, outermost first.
    """
    parts = name.split(b"/")
    return [ b"/".join(parts[:depth]) for depth in range(1, len(parts)) ]

  def _list_files(self, index: Path) -> list[str]:
    """
    List the paths an index changes against the last commit.

    Args:
      index: Index file that holds the edit.

    Returns:
      The repository-relative paths, sorted.

    Raises:
      TreeLeftoverError: When git fails.
    """
    # the names are read as bytes, because a file name need not be UTF-8 text
    # waiver: git CLI vocabulary and git's own environment variable, not domain constants
    listing = subprocess.run([ "git", "diff", "--cached", "--no-renames", "--name-only", "-z", self._HEAD ],
                             cwd = str(self._repo), env = { **os.environ, "GIT_INDEX_FILE": str(index) },
                             capture_output = True, check = False)
    return sorted(os.fsdecode(name) for name in self._split_names(listing))

  @staticmethod
  def _split_names(listing: subprocess.CompletedProcess[bytes]) -> list[bytes]:
    """
    Take the paths out of a finished git listing that ends every path with a null byte.

    Args:
      listing: The finished git command.

    Returns:
      The paths as git spells them.

    Raises:
      TreeLeftoverError: When the command failed.
    """
    # guard: an edit whose files cannot be named is not put away
    if listing.returncode != 0:
      raise TreeLeftoverError("no patch, git cannot list the files")
    return [ name for name in listing.stdout.split(b"\0") if name ]

  @staticmethod
  def _write(patch_path: Path, content: bytes) -> Path:
    """
    Write the patch in full or leave no file behind.

    Args:
      patch_path: Preferred file for the patch.
      content: The patch.

    Returns:
      The file the patch was written to.

    Raises:
      TreeLeftoverError: When the file cannot be written.
    """
    path = WorktreeTaskManager.find_free_path(patch_path)

    # the patch has to survive a power loss before the only other copy of the edit is discarded
    try:
      # waiver: file open mode, not a domain constant
      with path.open("xb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    except OSError as error:
      path.unlink(missing_ok = True)
      raise TreeLeftoverError(f"patch not written: {error.strerror or error}") from error
    return path

  def _check_rights(self) -> None:
    """
    Refuse to restore a checkout in which git tracks a file rights are read from.

    Raises:
      TreeLeftoverError: When the last commit or the index tracks such a path.
      subprocess.CalledProcessError: When git cannot read either.
    """

    # returning the checkout to its last commit would replace or delete the operator's own file
    if (path := find_checkout_rights_file(self._repo)) is not None:
      raise TreeLeftoverError(f"git tracks {path}, a file only the operator of this machine may write")

  def _clean(self, doomed: list[Path]) -> None:
    """
    Delete the given files and return the tracked files and the index to the last commit.

    Args:
      doomed: The files the patch holds and the last commit does not.

    Raises:
      TreeLeftoverError: When git fails.
      OSError: When a file cannot be deleted.
    """
    # only files the patch holds are deleted, never whatever git happens to call untracked
    for path in doomed:
      path.unlink(missing_ok = True)

      # a folder left empty goes with its last file
      for folder in path.parents:
        # guard: the checkout itself stays
        if folder == self._repo:
          break
        try:
          folder.rmdir()
        except OSError:
          break

    # the tracked files come back, and nothing staged stays
    # waiver: git CLI vocabulary, not domain constants
    self._git("reset", "--hard", "-q", self._HEAD)

  def _git(self, *args: str, index: Path | None = None, stdin: bytes = b"") -> bytes:
    """
    Run one git command in the checkout.

    Args:
      args: The git arguments.
      index: Index file the command works on; None for the checkout's own.
      stdin: Bytes handed to the command.

    Returns:
      The command's standard output.

    Raises:
      TreeLeftoverError: When the command fails.
    """
    # waiver: git's own environment variable, not a domain constant
    env = dict(os.environ) if index is None else { **os.environ, "GIT_INDEX_FILE": str(index) }

    # a submodule is a repository of its own, whatever the operator's configuration says about recursing into it
    done = subprocess.run([ "git", "-c", "submodule.recurse=false", *args ], cwd = str(self._repo), env = env,
                          input = stdin, capture_output = True, check = False)

    # guard: a command that succeeded has no failure to explain
    if done.returncode == 0:
      return done.stdout

    # the last line git printed is its reason; a command killed by a signal prints none
    # waiver: stdlib decode-error mode, not a domain constant
    said = done.stderr.decode(errors = "replace").strip().splitlines()
    raise TreeLeftoverError(f"patch step `git {args[0]}` failed: {said[-1] if said else f'exit {done.returncode}'}")
