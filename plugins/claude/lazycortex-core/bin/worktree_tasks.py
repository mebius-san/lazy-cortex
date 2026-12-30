"""
Lifecycle for job-isolated git worktrees, and the base merge that brings each job branch up to date.

An isolated expert job runs on its own branch inside a linked worktree under
`<repo>/<worktree_root>/job-<job_id>/`, so the primary checkout never leaves the base branch and
an agent's dirt or crash cannot touch the operator's tree. The manager creates the worktree off
fresh base (or off the job's existing branch on a continuation), merges base into the branch at every claim,
copies the gitignored local config in, runs the operator's bootstrap command, and removes the worktree once the
job ends — the branch always survives; reintegration into base belongs to the coordinator, never to the runtime.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath, PureWindowsPath

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  IncidentActor, IncidentKey, IncidentKind, IncidentPhase, IncidentResolution, IncidentSeverity, IncidentState,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_install_phases import ensure_self_ignoring_dir  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
# pylint: disable-next=import-error
from rights_commits import RightsFileCommitError, find_rights_file, refuse_rights_files

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


# ----------------------------------------------------------------------------------------
class WorktreeStartError(RuntimeError):
  """
  Raised when a job worktree cannot be created or provisioned.

  Covers an invalid `daemon.git.worktree_links` setting (not a list, or an entry that is not a string or names no
  path inside the repository), a git failure or directory collision while adding the worktree, and a failed
  provisioning (local config copy or links).
  """



# ----------------------------------------------------------------------------------------
class WorktreeMergeError(RuntimeError):
  """
  Failure to merge the base branch into a job branch inside its worktree.

  Reported for any way the merge cannot be completed, whether git refused it or it could not be concluded for base;
  the job branch is then left at its tip from before the merge, unless git cannot abort the merge or move the branch
  back, which the error then says.
  """



# ----------------------------------------------------------------------------------------
class ConflictKind(StrEnum):
  """
  The kinds of conflict a base merge records, named from the job branch's side.

  Attributes:
    BOTH_MODIFIED: Branch and base changed the same file in ways git could not merge on its own.
    BOTH_ADDED: Branch and base each added the file with different content.
    DELETED_BY_BRANCH: The branch deleted the file and base modified it.
    DELETED_BY_BASE: The branch modified the file and base deleted it.
    ADDED_BY_BRANCH: Only the branch has the path, the branch's side of a rename both sides made differently.
    ADDED_BY_BASE: Only base has the path, base's side of a rename both sides made differently.
    DELETED_BY_BOTH: The common ancestor's path that both sides renamed away differently.
  """

  # Branch and base changed the same file in ways git could not merge on its own.
  BOTH_MODIFIED = "both-modified"
  # Branch and base each added the file with different content.
  BOTH_ADDED = "both-added"
  # The branch deleted the file and base modified it.
  DELETED_BY_BRANCH = "deleted-by-branch"
  # The branch modified the file and base deleted it.
  DELETED_BY_BASE = "deleted-by-base"
  # Only the branch has the path, the branch's side of a rename both sides made differently.
  ADDED_BY_BRANCH = "added-by-branch"
  # Only base has the path, base's side of a rename both sides made differently.
  ADDED_BY_BASE = "added-by-base"
  # The common ancestor's path that both sides renamed away differently.
  DELETED_BY_BOTH = "deleted-by-both"



# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class MergeConflict:
  """
  One path where a base merge overrode the job branch's side.

  Attributes:
    path: Path relative to the worktree root, as git lists it.
    kind: The kind of conflict.
  """

  # Path relative to the worktree root, as git lists it.
  path: str
  # The kind of conflict.
  kind: ConflictKind



# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class BaseMerge:
  """
  Outcome of a base merge into a job branch.

  Attributes:
    base_ref: The ref that was merged, `origin/<base>` or the local base branch.
    base_commit: The commit `base_ref` resolved to.
    pre_merge_tip: The branch tip before the merge.
    merge_commit: The merge commit the merge created; None when the branch already contained base or was
      fast-forwarded to it.
    conflicts: The paths where base's side replaced the branch's, sorted by path.
  """

  # The ref that was merged.
  base_ref: str
  # The commit the merged ref resolved to.
  base_commit: str
  # The branch tip before the merge.
  pre_merge_tip: str
  # The merge commit; None when the branch already contained base or was fast-forwarded to it.
  merge_commit: str | None
  # The paths where base's side replaced the branch's, sorted by path.
  conflicts: tuple[MergeConflict, ...]



# ----------------------------------------------------------------------------------------
class WorktreeTaskManager:
  """
  Owns the linked-worktree lifecycle for isolated expert jobs.

  Each job gets one worktree directory named after its job id, checked out on the job's own branch. The manager
  brings base into a job branch at every claim, but never merges a branch back into base, never opens pull requests,
  and never registers state: a worktree lives exactly as long as the pump's synchronous run over one job, and
  anything left behind by a crash is removed either by the hourly orphan collection or, when its job is retried, by
  clearing the leftover, which keeps the uncommitted work as a patch. The daemon's main loop is serial by contract,
  so no live worktree exists while that collection runs.
  """

  # The incident-key prefix of a locked worktree the sweep left in place, followed by `<repo>/<directory>`.
  _SWEEP_LOCKED_PREFIX = "worktree:sweep-locked/"
  # The gitignored settings files of a checkout, copied into a worktree because git does not track them.
  _LOCAL_CONFIG = ( ".claude/settings.local.json", ".claude/lazy.settings.local.json" )
  # The failure a recording step returns when git could not list the worktree's untracked paths.
  _LISTING_FAILED = "could not list the worktree's untracked paths"
  # The step names a recording failure is reported under: the links of provisioning and the bootstrap command.
  _LINKS_STEP = "worktree_links"
  _BOOTSTRAP_STEP = "bootstrap"
  # The failure a bootstrap command that exits non-zero returns: its exit code and the tail of its output.
  _BOOTSTRAP_EXITED = "bootstrap exited {code}: {detail}"
  # The file inside a worktree's private git directory that records the byproducts its provisioning links and its
  # bootstrap created.
  _RECORD = "lazy-bootstrap-paths"
  # The excludes file beside the record that git, run for the job in that worktree, reads as `core.excludesFile`.
  _EXCLUDE = "lazy-bootstrap-exclude"
  # Characters gitignore reads as pattern syntax anywhere in a line, and those it reads so only at the line start.
  _GLOB_CHARS = b"\\*?["
  _LEAD_CHARS = b"!#"
  # The path segment that climbs out of a directory.
  _PARENT_SEGMENT = ".."
  # The ref of the commit a worktree has checked out.
  _HEAD = "HEAD"
  # The message of the merge commit that brings base into a job branch.
  _MERGE_MESSAGE = "Merge {base_ref} into the job branch"
  # Git options every base-merge command carries: a recorded resolution is never replayed, and a path is a literal.
  _MERGE_OPTIONS = ( "-c", "rerere.enabled=false", "--literal-pathspecs" )
  # The index stage that holds base's side of an unmerged path during a merge into the job branch.
  _BASE_STAGE = 3
  # The conflict kind of each set of index stages an unmerged path holds: 1 the common ancestor, 2 the branch,
  # 3 base.
  _KIND_BY_STAGES = {
    frozenset({ 1, 2, 3 }): ConflictKind.BOTH_MODIFIED,
    frozenset({ 2, 3 }): ConflictKind.BOTH_ADDED,
    frozenset({ 1, 3 }): ConflictKind.DELETED_BY_BRANCH,
    frozenset({ 1, 2 }): ConflictKind.DELETED_BY_BASE,
    frozenset({ 2 }): ConflictKind.ADDED_BY_BRANCH,
    frozenset({ 3 }): ConflictKind.ADDED_BY_BASE,
    frozenset({ 1 }): ConflictKind.DELETED_BY_BOTH,
  }

  def __init__(self,
               repo: Path,
               base_branch: str,
               *,
               worktree_root: str = ".worktrees",
               worktree_links: Sequence[str] = ()) -> None:
    """
    Bind the manager to one repository and its worktree configuration.

    Args:
      repo: Path-like reference to the primary checkout's root.
      base_branch: Branch that fresh job branches fork from.
      worktree_root: Repo-relative directory that holds the per-job worktrees.
      worktree_links: Repo-relative paths from `daemon.git.worktree_links` that every worktree carries from the
        primary checkout as links.
    """
    self._repo = Path(repo)
    self._base = base_branch
    self._root = self._repo / worktree_root
    self._links = worktree_links

  @property
  def repo(self) -> Path:
    """
    Repository root this manager is bound to.
    """
    return self._repo

  def _git(self,
           *args: str,
           cwd: Path | None = None,
           # waiver: stdlib decode-error mode, not a domain constant
           errors: str = "replace",
           env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """
    Run one git subcommand and return its completed process.

    Args:
      *args: git subcommand and arguments (without the leading `git`).
      cwd: Working directory for the invocation; the repository root by default.
      errors: How undecodable output bytes are decoded — replaced by default, kept as surrogate escapes when
        the caller reads paths.
      env: Full environment for the invocation, or None to inherit this process's own.

    Returns:
      The completed process, with stdout and stderr captured as text. The caller
      inspects `returncode` — failures are not raised here.
    """
    # the output is taken as bytes and decoded here: text mode would turn a carriage return inside a listed
    # name into a line feed, and a name has to come back exactly as git wrote it
    done = subprocess.run([ "git", *args ], cwd = str(cwd or self._repo), capture_output = True, check = False,
                          env = env)
    return subprocess.CompletedProcess(
      done.args, done.returncode,
      done.stdout.decode("utf-8", errors = errors), done.stderr.decode("utf-8", errors = errors),
    )

  @classmethod
  def validate_link(cls, rel: str) -> str | None:
    """
    Validate that a `daemon.git.worktree_links` entry names a path inside the repository.

    Args:
      rel: The entry as configured.

    Returns:
      None when the entry is a repo-relative path below the repository root, else a one-line refusal.
    """
    path = PurePosixPath(rel)

    # an empty entry, the root itself, an absolute path on any host, or a climb out of the tree names nothing inside
    if (not rel or path == PurePosixPath() or path.is_absolute() or PureWindowsPath(rel).anchor
        or cls._PARENT_SEGMENT in path.parts):
      return f"worktree_links entry {rel!r} is not a path inside the repository"
    return None

  def create(self, job_id: str, branch: str, *, start_point: str | None = None) -> tuple[Path, bool]:
    """
    Create and provision a worktree for one job, on a fresh or an existing branch.

    A fresh dispatch names a branch that does not exist yet — it is created off `start_point` when one is given,
    else off fresh base: the ref `find_base_ref` names, or the base branch name as given when that resolves
    nowhere, which git then reports. A continuation names the branch a prior dispatch already created, reuses it
    as-is, and ignores `start_point`.

    Guarantees:
      - The worktree root directory gains its own self-ignoring `.gitignore` before any
        worktree is added beneath it.
      - A `worktree_links` entry that is not a string or does not name a path inside the repository fails the
        creation before any worktree or branch is created.
      - A `start_point` beginning with `-` fails the creation of a fresh branch before the start point reaches git;
        a continuation ignores `start_point` whatever its value.
      - A `start_point` that does not resolve to a commit, a tree or a blob included, fails the creation before
        any branch or worktree is created; this applies only when the branch does not exist.
      - A provisioning failure removes the worktree it was provisioning and keeps the branch; no half-provisioned
        worktree is ever returned.
      - A commit that tracks a file rights are read from is NEVER checked out: a start point, base or existing branch
        that holds one fails the creation with `WorktreeStartError`, leaving no worktree and no new branch.

    Args:
      job_id: Job identifier; names the worktree directory.
      branch: Branch the worktree checks out, created when absent.
      start_point: Commit-ish a fresh branch forks off, replacing fresh base; it
        must resolve to a commit and must not begin with `-`, both for a fresh branch only. Ignored when the branch
        already exists.

    Returns:
      A `(worktree_path, branch_created)` pair; `branch_created` is False on a continuation.

    Raises:
      WorktreeStartError: When a configured link entry is invalid, a given `start_point` for a fresh branch begins
        with `-` or does not resolve to a commit (a tree or blob included), the commit the worktree would check out
        tracks a file rights are read from, the worktree cannot be created, or its provisioning (local config copy or
        links) fails.
    """
    wt = self.path_for(job_id)

    # whether the job branch already exists decides between a fresh dispatch and a continuation
    # waiver: git CLI vocabulary, not a domain constant
    branch_exists = self._git("rev-parse", "--verify", "--quiet", branch).returncode == 0

    # Contract:
    # The worktree root directory MUST gain its own self-ignoring `.gitignore` before any
    # worktree is added beneath it.

    # Contract:
    # A `worktree_links` entry that is not a string or does not name a path inside the repository fails the
    # creation with `WorktreeStartError` BEFORE any worktree or branch is created.

    # Contract:
    # A `start_point` beginning with `-` fails the creation of a fresh branch with `WorktreeStartError` BEFORE
    # the start point reaches git; a continuation ignores `start_point` whatever its value.

    # Contract:
    # A `start_point` that does not resolve to a commit, a tree or a blob included, fails the creation with
    # `WorktreeStartError` BEFORE any branch or worktree is created; this applies only when the branch
    # does not exist.

    # Contract:
    # A provisioning failure removes the worktree it was provisioning, keeps the branch, and raises
    # `WorktreeStartError`; no half-provisioned worktree is ever returned.

    # Contract:
    # A commit that tracks a file rights are read from is NEVER checked out: a start point, base or existing branch
    # that holds one fails the creation with `WorktreeStartError`, leaving no worktree and no new branch.

    # guard: a setting that is not a list of paths is the operator's to fix — refused before anything is created
    if not isinstance(self._links, ( list, tuple )):
      raise WorktreeStartError(f"worktree_links {self._links!r} is not a list of paths")
    for rel in self._links:
      # guard: an entry naming nothing inside the repository fails the job before any worktree exists
      if refusal := ( self.validate_link(rel) if isinstance(rel, str)
                      else f"worktree_links entry {rel!r} is not a path" ):
        raise WorktreeStartError(refusal)

    # guard: a start point that reads as a git option refuses a fresh branch before it reaches git; a continuation
    # ignores the start point whatever its value
    if not branch_exists and start_point and start_point.startswith("-"):
      raise WorktreeStartError(f"start point {start_point!r} is not a branch name")

    # guard: a named start point that is no commit refuses a fresh branch before any branch or worktree exists
    # waiver: git CLI vocabulary, not a domain constant
    if (not branch_exists and start_point
        and self._git("rev-parse", "--verify", "--quiet", f"{start_point}^{{commit}}").returncode != 0):
      raise WorktreeStartError(f"start point {start_point!r} does not resolve to a commit")

    # a base that resolves nowhere is handed to git as named, so the worktree add below reports it
    source = branch if branch_exists else start_point or self.find_base_ref() or self._base

    # a fresh branch forks from the very commit that is judged, wherever the name points by then
    if not branch_exists:
      # waiver: git CLI vocabulary, not a domain constant
      pinned = self._git("rev-parse", "--verify", "--quiet", f"{source}^{{commit}}")
      source = pinned.stdout.strip() or source

    # guard: a commit that tracks a file rights are read from would stand in for the operator's own in the worktree
    if refusal := self._find_rights_refusal(source):
      raise WorktreeStartError(refusal)

    # the worktree root itself must never reach the primary checkout's tracked tree — each
    # job directory beneath it is its own linked worktree with its own git bookkeeping
    ensure_self_ignoring_dir(self._root)
    if branch_exists:
      # continuation: the branch already carries the job's earlier commits — reuse it
      # waiver: git CLI vocabulary, not a domain constant
      add = self._git("worktree", "add", str(wt), branch)
    else:
      # fresh dispatch: fork off the named start point, else fresh base
      # waiver: git CLI vocabulary, not a domain constant
      add = self._git("worktree", "add", str(wt), "-b", branch, source)

    # guard: worktree add failed (dir collision, branch checked out elsewhere, git error)
    if add.returncode != 0:
      raise WorktreeStartError(f"worktree add {branch}: {add.stderr.strip()[-300:]}")

    # the fresh worktree receives the local config and the listed links
    failure = self._provision(wt)

    # guard: a worktree that could not be provisioned is removed rather than handed to a spawn
    if failure is not None:
      self.remove(wt)
      raise WorktreeStartError(failure)
    return wt, not branch_exists

  def path_for(self, job_id: str) -> Path:
    """
    Return the worktree directory a given job would occupy.

    Args:
      job_id: Job identifier; names the worktree directory.

    Returns:
      Path to the job's worktree directory, which need not exist.
    """
    return self._root / f"job-{job_id}"

  def find_base_ref(self) -> str | None:
    """
    Return the ref that stands for fresh base: the remote tracking branch when one exists, else the local base.

    A remote tip that tracks a file rights are read from is passed over for the last commit it shares with the local
    base branch.

    Guarantees:
      - While `origin/<base>` resolves to a commit, local base work that was not pushed is never picked up.
      - When the tip of `origin/<base>` tracks a file rights are read from, the answer is the last commit it shares
        with the local base branch instead.

    Returns:
      `origin/<base>` when it resolves to a commit, else the local base branch when that does, else None. For a
      remote tip that is passed over, the hash of the shared commit, or `origin/<base>` still when there is none.

    Raises:
      subprocess.CalledProcessError: If git cannot read the remote tip it resolved.
    """

    # Domain(runtime.git-safety):
    # # Jobs start from the last published commit that may be taken
    # A job's branch forks from the base branch as the remote last published it, and takes that same state in later,
    # so base work that was not pushed never reaches a job. When the published tip tracks a file rights are read
    # from, the jobs do not wait: they go on from the last commit that the published branch and the local base branch
    # share.
    # A start point, an existing branch or a base commit that itself tracks such a file is refused. No working copy
    # and no branch is made from it, and it is not merged into a job's branch.

    # Contract:
    # While `origin/<base>` resolves to a commit, neither a fresh branch's fork point nor a claim's base merge EVER
    # picks up local base work that was not pushed.

    # Contract:
    # When the tip of `origin/<base>` tracks a file rights are read from, the answer is the last commit it shares
    # with the local base branch instead.

    # the remote tracking ref is preferred, being what the daemon last fetched
    published = f"origin/{self._base}"
    for ref in ( published, self._base ):
      # guard: this ref names no commit
      # waiver: git CLI vocabulary, not a domain constant
      if self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode != 0:
        continue

      # the daemon does not take a tip that tracks a file rights are read from, and the jobs go on from the last
      # published commit it did take
      if ref == published and find_rights_file(self._repo, ref) is not None:
        # waiver: git CLI vocabulary, not a domain constant
        shared = self._git("merge-base", published, self._base)
        return shared.stdout.strip() or ref
      return ref

    # neither the remote tracking ref nor the local branch names a commit
    return None

  def _find_rights_refusal(self, ref: str) -> str | None:
    """
    Explain why the commit behind a ref may not be used.

    Args:
      ref: Anything git resolves to a commit.

    Returns:
      The refusal naming the commit and the path, or None when the commit tracks no file rights are read from or git
      cannot read the ref.
    """

    try:
      refuse_rights_files(self._repo, ref)
    except RightsFileCommitError as error:
      return str(error)
    except subprocess.CalledProcessError:
      # a ref git cannot read fails the git command that is about to use it, with git's own reason
      return None
    return None

  def merge_base_into_branch(self, wt: Path, base_ref: str, *, author: tuple[str, str] | None = None) -> BaseMerge:
    """
    Bring base into the job branch checked out in a worktree, resolving every conflict in favour of base.

    Guarantees:
      - A branch that already contains base is left as it is; a branch with no commits of its own beyond an older
        base is fast-forwarded to base; any other branch gets a merge commit whose parents are its tip and base.
      - Every conflict is resolved for base: a conflicting hunk takes base's text, a path base deleted is removed,
        a path base has takes base's version. Changes of the branch that do not conflict stay.
      - Every path where base's side replaced the branch's is reported in the returned conflicts, with its kind of
        conflict.
      - On every failure no merge is left in progress in the worktree and the branch stays exactly at its tip from
        before the call, a merge commit that landed but cannot be read back included; only when git cannot abort the
        merge or move the branch back does the raised error say so.
      - A merge commit is the only way the call moves the branch other than a fast-forward to base.
      - A base commit or a branch tip that tracks a file rights are read from fails the call with
        `WorktreeMergeError`, and the branch does not move.

    Args:
      wt: Path to the job's worktree, checked out on the job branch.
      base_ref: The ref to merge, as `find_base_ref` returned it.
      author: Name and email the merge commit is authored under, or None for the ambient identity.

    Returns:
      What the merge did, with the branch tip before it, the merged commit, the merge commit when one was made,
      and the paths where base won a conflict.

    Raises:
      WorktreeMergeError: When the branch tip or the base commit cannot be read, git refuses the merge for a reason
        other than a conflict, a conflict cannot be resolved for base, the concluding commit fails, the merge
        commit that landed cannot be read back, or the base commit or the branch tip tracks a file rights are read
        from.
    """

    # Contract:
    # On every failure `merge_base_into_branch` leaves no merge in progress in the worktree and the job branch
    # EXACTLY at its tip from before the call, a merge commit that landed but cannot be read back included — unless
    # git cannot abort the
    # merge or move the branch back, which the raised error then says; a merge commit is the only way the call moves
    # the branch other than a fast-forward to base.

    # Contract:
    # A branch that already contains base is NEVER touched; a branch with no commits of its own beyond an older base
    # is fast-forwarded to base; any other branch gets ONE merge commit whose parents are its tip and base. Every
    # conflict is resolved for base, the branch's non-conflicting changes stay, and EVERY path where base's side
    # replaced the branch's is reported in `conflicts` with its kind — the job redoes exactly what that list names.

    # Contract:
    # A base commit or a branch tip that tracks a file rights are read from fails the call with `WorktreeMergeError`,
    # and the branch does not move.

    # Domain(runtime.job-execution):
    # # Base merged into a job branch at every claim
    # Whenever an isolated job is claimed on its own branch, the base branch is merged into that branch first, so
    # the work starts from everything already accepted, and a conflict with base shows up at once instead of after
    # the work has been reviewed. Base is already accepted and the branch is not, so every conflict is decided for
    # base: a conflicting passage takes base's text, a file base deleted goes, a file base has takes base's version,
    # while the branch's changes that do not collide stay as they were. Each path where base's side replaced the
    # branch's is recorded with the kind of collision and the branch tip from before the merge, so the job can redo
    # what the branch lost on top of base's version. A branch that already contains base gets no merge, and one with
    # no work of its own simply moves forward to base.

    # the branch tip and the base commit the merge works from
    pre_merge_tip = self._find_commit(wt, self._HEAD)
    base_commit = self._find_commit(wt, f"{base_ref}^{{commit}}")

    # guard: without both commits there is nothing to compare, and the branch is not touched
    if pre_merge_tip is None or base_commit is None:
      raise WorktreeMergeError(f"could not read the branch tip or the commit of {base_ref}")

    # guard: base may not bring in, nor the branch keep, a file rights are read from
    if refusal := self._find_rights_refusal(base_commit) or self._find_rights_refusal(pre_merge_tip):
      raise WorktreeMergeError(refusal)

    # the answer of every path that makes no merge commit
    nothing = BaseMerge(base_ref, base_commit, pre_merge_tip, None, ())

    # a branch that already contains base is left as it is
    if self._is_ancestor(wt, base_commit, pre_merge_tip):
      return nothing

    # a branch with no own commits beyond an older base moves forward to base; no conflict is possible
    if self._is_ancestor(wt, pre_merge_tip, base_commit):
      # waiver: git CLI vocabulary, not a domain constant
      self._merge_step(wt, "merge", "--ff-only", "-q", base_commit, what = "fast-forward")
      return nothing

    # a first merge, aborted, names every conflict before the second resolves them for base
    conflicts = self._probe_conflicts(wt, base_commit)
    message = self._MERGE_MESSAGE.format(base_ref = base_ref)
    env = self._make_author_env(author)
    merge = self._git(
      # waiver: git CLI vocabulary, not a domain constant
      *self._MERGE_OPTIONS, "merge", "--no-ff", "--no-edit", "-X", "theirs", "-m", message, base_commit,
      cwd = wt, env = env,
    )

    # a merge that stopped on conflicts `-X theirs` cannot settle is finished by hand, for base
    if merge.returncode != 0:
      self._conclude(wt, message, env, merge)

    # the branch now ends in the merge commit
    merge_commit = self._find_commit(wt, self._HEAD)

    # guard: the commit landed but its hash cannot be read — the branch goes back to its tip,
    # never reported as no merge
    if merge_commit is None:
      raise self._undo_merge_commit(wt, pre_merge_tip)
    return BaseMerge(base_ref, base_commit, pre_merge_tip, merge_commit, conflicts)

  def undo_merge(self, wt: Path, merge: BaseMerge) -> str | None:
    """
    Move a job branch back to its tip from before a base merge that landed.

    Args:
      wt: Path to the job's worktree, checked out on the job branch.
      merge: What the base merge did.

    Returns:
      None when the branch is back at its earlier tip, else a one-line failure description.
    """
    return self._reset_branch(wt, merge.pre_merge_tip)

  def _reset_branch(self, wt: Path, tip: str) -> str | None:
    """
    Reset the branch checked out in a worktree, its index and its tree to a commit.

    Args:
      wt: Path to the worktree directory.
      tip: The commit the branch is reset to.

    Returns:
      None when the reset succeeded, else the tail of git's output.
    """
    # waiver: git CLI vocabulary, not a domain constant
    done = self._git("reset", "-q", "--hard", tip, cwd = wt)
    return None if done.returncode == 0 else self._format_tail(done)

  def _undo_merge_commit(self, wt: Path, pre_merge_tip: str) -> WorktreeMergeError:
    """
    Move a job branch back to its tip from before a merge commit that cannot be read back.

    Args:
      wt: Path to the worktree directory.
      pre_merge_tip: The branch tip before the merge.

    Returns:
      The error for the caller to raise, saying whether the branch could be moved back.
    """
    # the branch, its index and its tree return to the tip from before the merge
    failure = self._reset_branch(wt, pre_merge_tip)

    # the error names the unreadable merge commit, and the branch left on it when the reset failed too
    if failure is not None:
      return WorktreeMergeError(f"the merge commit cannot be read back, and the branch could not be moved back to "
                                f"{pre_merge_tip}: {failure}")
    # waiver: one-off human-facing message
    return WorktreeMergeError("the merge commit cannot be read back")

  def _find_commit(self, wt: Path, ref: str) -> str | None:
    """
    Return the commit a ref resolves to in a worktree.

    Args:
      wt: Path to the worktree directory.
      ref: The ref or revision expression to resolve.

    Returns:
      The full commit hash, or None when the ref does not resolve.
    """
    # waiver: git CLI vocabulary, not a domain constant
    done = self._git("rev-parse", "--verify", "--quiet", ref, cwd = wt)
    return done.stdout.strip() if done.returncode == 0 else None

  def _is_ancestor(self, wt: Path, older: str, newer: str) -> bool:
    """
    Tell whether one commit is an ancestor of another, or the same commit.

    Args:
      wt: Path to the worktree directory.
      older: The commit that may be the ancestor.
      newer: The commit whose history is searched.

    Returns:
      True when `older` is reachable from `newer`.
    """
    # waiver: git CLI vocabulary, not a domain constant
    return self._git("merge-base", "--is-ancestor", older, newer, cwd = wt).returncode == 0

  @staticmethod
  def _make_author_env(author: tuple[str, str] | None) -> dict[str, str] | None:
    """
    Return the environment a merge commit is made in, carrying the given author.

    Args:
      author: Name and email of the author, or None for the ambient identity.

    Returns:
      The environment with the author set, or None to inherit this process's own.
    """
    # guard: no author given — the merge commit takes the ambient identity
    if author is None:
      return None

    # the inherited environment with the author pinned on top
    # waiver: git environment-variable names, not domain constants
    return { **os.environ, "GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1] }

  def _is_merge_in_progress(self, wt: Path) -> bool:
    """
    Tell whether a merge is in progress in a worktree.

    Args:
      wt: Path to the worktree directory.

    Returns:
      True when the worktree has a merge head.
    """
    # waiver: git ref name of a merge in progress, not a domain constant
    return self._find_commit(wt, "MERGE_HEAD") is not None

  def _abort_merge(self, wt: Path) -> None:
    """
    Abort the merge in progress in a worktree, if any, returning the tree to the branch tip.

    Args:
      wt: Path to the worktree directory.

    Raises:
      WorktreeMergeError: When a merge is in progress and the abort fails.
    """
    # guard: nothing in progress — nothing to abort
    if not self._is_merge_in_progress(wt):
      return

    # the abort returns the tree and the index to the branch tip
    # waiver: git CLI vocabulary, not a domain constant
    done = self._git("merge", "--abort", cwd = wt)

    # guard: a merge that cannot be aborted leaves the worktree mid-merge — reported, never ignored
    if done.returncode != 0:
      raise WorktreeMergeError(f"merge --abort failed: {self._format_tail(done)}")

  def _abort_with_error(self, wt: Path, reason: str) -> WorktreeMergeError:
    """
    Abort the merge in progress and return the error that reports the reason.

    Args:
      wt: Path to the worktree directory.
      reason: One-line cause of the failure.

    Returns:
      The error for the caller to raise.

    Raises:
      WorktreeMergeError: When aborting the merge in progress fails.
    """
    # the merge goes first, so the branch is left at its earlier tip whatever the caller does next
    self._abort_merge(wt)
    return WorktreeMergeError(reason)

  @staticmethod
  def _format_tail(done: subprocess.CompletedProcess) -> str:
    """
    Return the last part of a failed git command's output, on one line.

    Args:
      done: The completed git process.

    Returns:
      Up to 300 characters of its error output, or of its standard output when that is empty.
    """
    return " ".join((done.stderr or done.stdout).split())[-300:]

  def _merge_step(self, wt: Path, *args: str, what: str) -> None:
    """
    Run one git step of a base merge, failing the merge when it fails.

    Args:
      wt: Path to the worktree directory.
      *args: The git subcommand and its arguments.
      what: Name of the step, used in the failure message.

    Raises:
      WorktreeMergeError: When the step exits non-zero; any merge in progress is aborted first.
    """
    done = self._git(*self._MERGE_OPTIONS, *args, cwd = wt)

    # guard: the step failed — the merge is undone before the failure goes up
    if done.returncode != 0:
      raise self._abort_with_error(wt, f"{what} failed: {self._format_tail(done)}")

  def _read_unmerged(self, wt: Path) -> dict[str, frozenset[int]]:
    """
    Return the unmerged paths of a worktree's index with the stages each one holds.

    Args:
      wt: Path to the worktree directory.

    Returns:
      Each unmerged path, as git lists it, mapped to its index stages.

    Raises:
      WorktreeMergeError: When the listing cannot be read; any merge in progress is aborted first.
    """
    # waiver: git CLI vocabulary and stdlib decode-error mode, not domain constants
    done = self._git("ls-files", "-u", "-z", cwd = wt, errors = "surrogateescape")

    # guard: a failed listing is never read as "nothing unmerged"
    if done.returncode != 0:
      raise self._abort_with_error(wt, f"could not list the unmerged paths: {self._format_tail(done)}")

    # each NUL-terminated record is `<mode> <object> <stage>\t<path>`
    stages: dict[str, set[int]] = {}
    # waiver: git record separators, not domain constants
    for record in filter(None, done.stdout.split("\0")):
      meta, path = record.split("\t", 1)
      stages.setdefault(path, set()).add(int(meta.split()[-1]))
    return { path: frozenset(found) for path, found in stages.items() }

  def _probe_conflicts(self, wt: Path, base_commit: str) -> tuple[MergeConflict, ...]:
    """
    Name every path where merging base into the branch conflicts, leaving the worktree as it was.

    Args:
      wt: Path to the worktree directory.
      base_commit: The base commit to merge.

    Returns:
      The conflicting paths with their kinds, sorted by path.

    Raises:
      WorktreeMergeError: When git refuses the trial merge for a reason other than a conflict, its conflicts cannot
        be listed, or it cannot be aborted.
    """
    # a plain merge that commits nothing stops on every conflict `-X theirs` would otherwise settle silently
    # waiver: git CLI vocabulary, not a domain constant
    trial = self._git(*self._MERGE_OPTIONS, "merge", "--no-commit", "--no-ff", base_commit, cwd = wt)

    # guard: no merge in progress after a failed trial — git refused it before any conflict arose
    if trial.returncode != 0 and not self._is_merge_in_progress(wt):
      raise WorktreeMergeError(f"merge failed: {self._format_tail(trial)}")

    # the conflicts are read before the trial is aborted, which returns the tree to the branch tip
    unmerged = self._read_unmerged(wt)
    self._abort_merge(wt)
    return tuple(MergeConflict(path, self._KIND_BY_STAGES[stages]) for path, stages in sorted(unmerged.items()))

  def _conclude(self,
                wt: Path,
                message: str,
                env: dict[str, str] | None,
                merge: subprocess.CompletedProcess) -> None:
    """
    Finish a base merge that stopped on conflicts, resolving them for base.

    Args:
      wt: Path to the worktree directory.
      message: The merge commit's message.
      env: The environment carrying the merge commit's author, or None for the ambient one.
      merge: The merge command that stopped.

    Raises:
      WorktreeMergeError: When the merge stopped for a reason other than a conflict, a path cannot be settled, or
        the commit fails; the merge is aborted first.
    """
    # guard: no merge in progress — git refused the merge before it started
    if not self._is_merge_in_progress(wt):
      raise WorktreeMergeError(f"merge failed: {self._format_tail(merge)}")

    # what the stopped merge left unmerged, with the index stages each path holds
    unmerged = self._read_unmerged(wt)

    # guard: a stopped merge with nothing unmerged was refused for another reason, a hook for one
    if not unmerged:
      raise self._abort_with_error(wt, f"merge failed: {self._format_tail(merge)}")

    # the paths split by whether base has them: base's own stage decides
    take = sorted(path for path, stages in unmerged.items() if self._BASE_STAGE in stages)
    drop = sorted(path for path, stages in unmerged.items() if self._BASE_STAGE not in stages)

    # a path base has takes base's version and is marked resolved
    if take:
      # waiver: git CLI vocabulary, not a domain constant
      self._merge_step(wt, "checkout", "--theirs", "--", *take, what = "taking base's version")
      # waiver: git CLI vocabulary, not a domain constant
      self._merge_step(wt, "add", "--", *take, what = "taking base's version")

    # a path base lacks is removed from the tree and the index
    if drop:
      # waiver: git CLI vocabulary, not a domain constant
      self._merge_step(wt, "rm", "-q", "-f", "--", *drop, what = "removing what base deleted")

    # guard: a path still unmerged would make the commit fail or carry conflict markers
    if self._read_unmerged(wt):
      raise self._abort_with_error(wt, "unmerged paths remain after resolving for base")

    # the merge commit concludes the merge under the given author
    # waiver: git CLI vocabulary, not a domain constant
    done = self._git(*self._MERGE_OPTIONS, "commit", "-q", "--no-edit", "-m", message, cwd = wt, env = env)

    # guard: the commit failed, a hook or a missing identity among the causes
    if done.returncode != 0:
      raise self._abort_with_error(wt, f"merge commit failed: {self._format_tail(done)}")

  def _provision(self, wt: Path) -> str | None:
    """
    Equip a worktree with the primary checkout's gitignored local config and the configured linked paths.

    A fresh worktree materialises only tracked files, so the gitignored local settings layer is absent and is
    copied in as regular files so job agents inherit the permission and path posture. The paths listed in
    `daemon.git.worktree_links` follow as links; anything else of the execution environment is the bootstrap
    command's business.

    Args:
      wt: Path to the worktree directory to provision.

    Returns:
      None when the worktree is provisioned, else a one-line failure description. A failure is returned, never
      raised, when the `.claude/` directory cannot be created, a local config file cannot be copied, or the
      linked paths cannot be carried.
    """

    # Domain(runtime.job-execution):
    # # Config inheritance for an isolated job worktree
    # A freshly created job worktree materialises only the files git tracks, so the
    # gitignored local configuration layer an ordinary checkout carries is simply absent
    # from it. That layer is copied in explicitly, as regular files, so a job's agents
    # inherit the same permission and path posture as the primary checkout. It cannot be
    # linked instead: the agent runtime treats a linked worktree as an untrusted workspace
    # and refuses permission rules read from a local settings file that is a link, which
    # would leave the job's agents with no permissions at all. The copy is a snapshot taken
    # when the worktree is created; later changes to the primary checkout's local
    # configuration do not reach a job already running. The rest of the execution
    # environment a worktree also lacks — installed packages, a virtualenv, anything else
    # gitignored — reaches it only by the two routes the operator configures: the paths
    # listed to be shared as links with the primary checkout, and the isolation's own
    # bootstrap step, which runs after those links exist.

    # the local config layer lives under `.claude/`, which a worktree of a branch without it lacks
    try:
      # waiver: filesystem path idiom, not a domain constant
      ( wt / ".claude" ).mkdir(parents = True, exist_ok = True)
    except OSError as error:
      return f"local config could not be copied: {' '.join(str(error).split())}"
    for rel in self._LOCAL_CONFIG:
      src = self._repo / rel
      dst = wt / rel

      # guard: no local config file to copy, or the worktree already holds one
      if not src.is_file() or dst.exists() or dst.is_symlink():
        continue

      # Decision: copy the file, not symlink it — Claude Code drops `permissions.allow` from a
      # `settings.local.json` that is a symlink inside a linked worktree as untrusted, so a link
      # would leave the job's agent with no permissions at all

      # place a regular-file copy of the local config layer in the worktree; a failed copy fails the provisioning
      try:
        shutil.copyfile(src, dst)
      except OSError as error:
        return f"local config could not be copied: {rel}: {' '.join(str(error).split())}"

    # the listed paths of the execution environment follow as links, recorded so they never count as dirt
    return self._carry_links(wt)

  def _carry_links(self, wt: Path) -> str | None:
    """
    Link each listed path of the primary checkout into a worktree and record the links as its byproducts.

    Args:
      wt: Path to the worktree directory.

    Returns:
      None when every listed path is linked or skipped, else a one-line failure description.
    """

    # Domain(runtime.job-execution):
    # # Execution environment carried into an isolated job worktree
    # The operator may list paths of the primary checkout that a job's working copy must share, such as
    # the project's virtual environment: each one reaches the working copy as a link, so nothing is
    # rebuilt or copied. A listed path that is itself a link in the checkout arrives as a link to the
    # same place the original points at: a target given relative to the original's own directory is
    # first anchored there, since the working copy sits elsewhere, and no further link is followed; a
    # real file or directory arrives as a link to the checkout's own path. A listed path the checkout
    # does not hold, or one the working copy already holds, is left alone. The links exist before the
    # preparation step runs, and like that step's own byproducts they are recorded in the working copy's
    # private list, so they never count as the job's dirt. A link that cannot be made or recorded fails
    # the job before its agent starts.

    # guard: nothing listed — the worktree carries no extra paths and no record is written for them
    if not self._links:
      return None

    # the untracked paths before the links, so the record holds exactly what linking added
    before = self._untracked(wt)

    # guard: without the listing taken before the links, what they created cannot be told apart
    if before is None:
      return f"{self._LINKS_STEP} {self._LISTING_FAILED}"

    # each listed path is linked into the worktree where the checkout has it and the worktree does not
    for rel in self._links:
      src = self._repo / rel
      dst = wt / rel

      # guard: nothing to carry, or the worktree already holds the path
      if not os.path.lexists(src) or os.path.lexists(dst):
        continue

      # a link in the checkout points the worktree's link at its own target, a relative one anchored at the checkout
      # link's directory (a join keeps an absolute target as is); anything else is linked to the checkout's path
      try:
        target = os.path.join(src.parent, os.readlink(src)) if src.is_symlink() else str(src)
        dst.parent.mkdir(parents = True, exist_ok = True)
        dst.symlink_to(target)
      except OSError as error:
        return f"{self._LINKS_STEP} could not link {rel}: {' '.join(str(error).split())}"
    return self._record_created(wt, before, self._LINKS_STEP)

  def _untracked(self, wt: Path) -> set[str] | None:
    """
    Return the untracked and ignored top-level paths git reports for a worktree.

    Paths that an existing ignore rule already excludes are listed alongside the plain untracked ones,
    so a path matching such a rule is still seen.

    Args:
      wt: Path to the worktree directory to inspect.

    Returns:
      One entry per untracked or ignored file or directory, the path as git lists it unquoted,
      undecodable bytes kept as surrogate escapes — an untracked directory reports itself as one
      entry, not the files inside it. None when the listing could not be read.
    """
    status = self._git(
      # waiver: git CLI vocabulary, not a domain constant
      "status", "--porcelain", "-z", "--untracked-files=normal", "--ignored=matching", cwd = wt,
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "surrogateescape",
    )

    # guard: a failed listing answers nothing — it is never read as "no untracked paths"
    if status.returncode != 0:
      return None

    # walk the NUL-separated entries, each `XY<space>path`, keeping the untracked and ignored ones
    found: set[str] = set()
    # waiver: git porcelain record separator, not a domain constant
    entries = iter(status.stdout.split("\0"))
    for entry in entries:
      # a rename or copy entry is followed by its origin path as a separate record — skip it
      # waiver: git porcelain status letters and column width, not domain constants
      if "R" in entry[:2] or "C" in entry[:2]:
        next(entries, None)
      # waiver: git porcelain prefixes and prefix width, not domain constants
      elif entry[:3] in ("?? ", "!! "):
        found.add(entry[3:])
    return found

  def bootstrap(self, wt: Path, cmd: str | None) -> str | None:
    """
    Run the operator's bootstrap command inside a freshly created worktree and keep what it produced out of the
    worktree's untracked paths.

    Rebuilds the gitignored execution environment a worktree does not materialise. Runs on
    every creation — a continuation's worktree was removed after the previous run, so it
    bootstraps anew.

    Guarantees:
      - Whatever new untracked paths the command produces are recorded, exactly as git lists them, in a record
        file inside the worktree's own private git directory, the one git names for that worktree alone. No
        ignore file is ever written: neither a `.gitignore` the repository may track nor an exclude file git
        shares with the main checkout and every other worktree. The record dies with the worktree, and nothing
        is written when the command created nothing untracked.
      - The paths an earlier provisioning step of the same worktree recorded, the links of `worktree_links`, stay
        in the record and in the excludes file after the bootstrap writes its own.
      - Beside the record, a private excludes file holds the operator's effective global excludes followed by one
        anchored literal line per recorded path, so git run for the job with it as `core.excludesFile` ignores
        exactly those paths and keeps every global rule.
      - The isolated job's dirty check ignores exactly the recorded paths and nothing else, whatever characters
        their names hold, so a sibling a name would match as a pattern still counts as dirt.
      - A produced name containing a newline or a carriage return makes the bootstrap fail with a one-line
        failure naming the path in escaped form; nothing is recorded for that bootstrap, not even the other
        names.
      - When the listing of untracked paths cannot be read, before or after the command, the bootstrap fails
        with a one-line failure and nothing is written; a failed listing is never read as "nothing untracked".

    Notes:
      - No own timeout: bounded by the daemon's per-routine timeout that already bounds the
        pump run this call is part of, the same bound the spawn itself lives under.

    Args:
      wt: Path to the worktree directory to bootstrap.
      cmd: Shell command from `daemon.git.worktree_bootstrap_cmd`, or None to skip.

    Returns:
      None on success or when no command is configured, else a one-line failure description. A failure is
      returned when the command failed, when a produced name holds a newline or a carriage return, when the
      listing of untracked paths could not be read, when the global excludes could not be read, or when the
      record or excludes file could not be resolved or written.
    """

    # Contract:
    # Every new untracked path the bootstrap command produces MUST be recorded, exactly as git lists it, in a
    # record file inside the worktree's own private git directory. No ignore file is EVER written: neither a
    # `.gitignore` the repository may track nor an exclude file git shares with the main checkout and the other
    # worktrees. Nothing is written when the command created nothing untracked.

    # Contract:
    # The paths an earlier provisioning step of the same worktree recorded — the links of `worktree_links` — STAY
    # in the record and in the excludes file after the bootstrap writes its own.

    # Contract:
    # Beside the record, a private excludes file MUST hold the operator's effective global excludes first, then one
    # anchored, gitignore-escaped line per recorded path, so git run with it as `core.excludesFile` ignores exactly
    # the recorded paths and still applies every global rule.

    # Contract:
    # The isolated job's dirty check ignores exactly the recorded paths and nothing else, whatever characters
    # their names hold, so a sibling that a name would match as a pattern still counts as dirt.

    # Contract:
    # A produced name that contains a newline or a carriage return FAILS the bootstrap: it returns a one-line
    # failure naming the path in escaped form, and NOTHING is recorded for that bootstrap, not even the other
    # names.

    # Contract:
    # When the listing of untracked paths cannot be read, either before or after the command, the bootstrap
    # FAILS with a one-line failure and NOTHING is written. A failed listing is NEVER read as "nothing
    # untracked".

    # Domain(runtime.job-execution):
    # # Bootstrap byproducts declared ignorable
    # Building an isolated job's execution environment is expected to leave new files behind
    # that never existed in the tracked tree — installed packages, caches, generated
    # artifacts. A job that leaves its working copy dirty is judged to have failed, so what the
    # preparation step produced must not count as the job's own dirt. Whatever it creates is
    # therefore recorded in a private list that belongs to this one working copy and disappears
    # with it. No ignore list is touched: the project's own may be tracked, and the version-control
    # tool's exclude list is shared with the main checkout and every other working copy, so a line
    # written there would leak into all of them and outlive the job. The dirty check skips exactly
    # the recorded byproducts and nothing else. So that the job's own agent cannot commit them
    # either, the same working copy also gets a private ignore list — the operator's personal
    # ignore rules followed by one literal line per byproduct — which only the job's agent and the
    # job's own checks are pointed at. A byproduct whose name holds a line break fails the
    # preparation, and nothing is recorded. A listing of byproducts that cannot be read fails the
    # preparation as well; a failed listing is never taken to mean that there are no byproducts.

    # guard: no bootstrap configured — the worktree runs on tracked files alone
    if not cmd:
      return None

    # the untracked paths before the command, so the record holds exactly what the command created
    before = self._untracked(wt)

    # guard: without the listing taken before the command, what the command created cannot be told apart
    if before is None:
      return f"{self._BOOTSTRAP_STEP} {self._LISTING_FAILED}"

    # the command runs through the shell inside the worktree, its output kept for the failure report
    proc = subprocess.run(
      # waiver: shell invocation idiom shared with the post-push hook, not a domain constant
      [ "sh", "-c", cmd ], cwd = str(wt),
      capture_output = True, text = True, check = False, encoding = "utf-8",
      # waiver: stdlib decode-error mode, not a domain constant
      errors = "replace",
    )

    # guard: bootstrap failed — the caller fails the job rather than spawning into a broken env
    if proc.returncode != 0:
      detail = (proc.stderr or proc.stdout).strip()[-300:]
      return self._BOOTSTRAP_EXITED.format(code = proc.returncode, detail = detail)

    # what the command produced joins the record, beside the links provisioning recorded
    return self._record_created(wt, before, self._BOOTSTRAP_STEP)

  def _record_created(self, wt: Path, before: set[str], step: str) -> str | None:
    """
    Record the untracked paths that appeared in a worktree since an earlier listing, keeping those already recorded.

    Args:
      wt: Path to the worktree directory.
      before: The untracked paths listed before the step that created the new ones.
      step: Name of the step that created the paths, `worktree_links` or `bootstrap`; prefixes every failure.

    Returns:
      None when nothing new appeared or the new paths were recorded, else a one-line failure description
      starting with the step name.
    """
    after = self._untracked(wt)

    # guard: without the listing taken after the step, what the step created is unknown
    if after is None:
      return f"{step} {self._LISTING_FAILED}"

    # what the step added, in a stable order
    created = sorted(after - before)

    # guard: the step created nothing untracked — nothing to record
    if not created:
      return None

    # a name holding a line terminator is refused, as it would show up split in a line-based status listing
    # waiver: line terminators, not domain constants
    unlistable = [ path for path in created if "\n" in path or "\r" in path ]

    # guard: a produced name cannot be recorded — the step fails and nothing is written
    if unlistable:
      # waiver: stdlib codec names and list separator, not domain constants
      escaped = ", ".join(path.encode("unicode_escape").decode("ascii") for path in unlistable)
      return f"{step} produced a path no record can hold: {escaped}"

    # the paths go to the worktree's private git directory, never to an ignore file another checkout reads; what an
    # earlier step of the same worktree recorded stays recorded
    recorded = sorted(set(created) | self.read_recorded_paths(wt))
    failure = self._write_record(wt, recorded) or self._write_exclude(wt, recorded)

    # a write failure is reported under the step whose paths it was recording
    return None if failure is None else f"{step} {failure}"

  @staticmethod
  def _record_file(wt: Path) -> Path | None:
    """
    Return the record file of provisioning and bootstrap byproducts inside a worktree's private git directory.

    Args:
      wt: Path to the worktree directory.

    Returns:
      The record path, which need not exist, or None when git could not name the worktree's git directory.
    """
    done = subprocess.run(
      # waiver: git CLI vocabulary, not a domain constant
      [ "git", "rev-parse", "--git-dir" ], cwd = str(wt), capture_output = True, check = False,
    )

    # guard: git could not name the private git directory
    if done.returncode != 0 or not done.stdout.strip():
      return None

    # git names the directory relative to the worktree unless it lies elsewhere, and a join keeps an absolute answer
    # waiver: line terminator of the git answer, not a domain constant
    return wt / os.fsdecode(done.stdout.rstrip(b"\n")) / WorktreeTaskManager._RECORD

  def _write_record(self, wt: Path, paths: list[str]) -> str | None:
    """
    Write the recorded byproduct paths into the record file of a worktree's private git directory.

    Args:
      wt: Path to the worktree directory.
      paths: Paths relative to the worktree root, as git lists them unquoted.

    Returns:
      None when the record holds the paths, else a one-line failure description when the file cannot be resolved
      or written.
    """
    record = self._record_file(wt)

    # guard: git could not name the private git directory — nothing is written
    if record is None:
      # waiver: one-off human-facing message
      return "could not locate the worktree's private git directory"

    # NUL-separated bytes keep every name exactly as git listed it
    try:
      # waiver: NUL record separator, not a domain constant
      record.write_bytes(b"".join(os.fsencode(path) + b"\0" for path in paths))
    except OSError as error:
      return f"could not write the worktree's record file: {' '.join(str(error).split())}"
    return None

  def _global_excludes(self, wt: Path) -> bytes | None:
    """
    Return the content of the excludes file git applies in a worktree before any job override.

    Args:
      wt: Path to the worktree directory.

    Returns:
      The file's bytes, empty when no such file exists, or None when the configuration or the file cannot be read.
    """
    # `--path` expands a leading `~` the way git itself does when it reads the key
    # waiver: git CLI vocabulary, not a domain constant
    done = subprocess.run([ "git", "config", "--path", "--get", "core.excludesFile" ],
                          cwd = str(wt), capture_output = True, check = False)

    # a configured file wins; exit 1 with no output means unset, and git falls back to its default location
    if done.returncode == 0 and done.stdout.strip():
      # waiver: line terminator of the git answer, not a domain constant
      source = wt / os.fsdecode(done.stdout.rstrip(b"\n"))
    elif done.returncode == 1:
      # waiver: XDG base-directory variable and git's default excludes location, not domain constants
      xdg = os.environ.get("XDG_CONFIG_HOME")
      # waiver: XDG base-directory default and git's default excludes location, not domain constants
      source = ( Path(xdg) if xdg else Path.home() / ".config" ) / "git" / "ignore"
    else:
      return None

    # git skips an excludes file that does not exist, so its absence contributes no rule
    try:
      return source.read_bytes()
    except FileNotFoundError:
      return b""
    except OSError:
      return None

  @classmethod
  def _ignore_line(cls, path: str) -> bytes:
    """
    Return the anchored gitignore line that matches exactly one path as git lists it.

    Args:
      path: Path relative to the worktree root, a directory carrying its trailing slash.

    Returns:
      The line, terminated by a line feed.
    """
    raw = os.fsencode(path)
    # waiver: gitignore directory marker, not a domain constant
    directory = raw.endswith(b"/")
    body = raw[:-1] if directory else raw

    # every glob character is escaped, a leading negation or comment character too
    escaped = bytearray()
    for index, byte in enumerate(body):
      char = bytes([ byte ])
      if char in cls._GLOB_CHARS or ( index == 0 and char in cls._LEAD_CHARS ):
        # waiver: gitignore escape character, not a domain constant
        escaped += b"\\"
      escaped += char

    # gitignore drops unescaped trailing spaces, so each one is escaped
    # waiver: gitignore escape syntax, not a domain constant
    kept = bytes(escaped).rstrip(b" ")
    # waiver: gitignore escape syntax, not a domain constant
    kept += b"\\ " * ( len(escaped) - len(kept) )

    # the leading slash anchors the line at the worktree root
    # waiver: gitignore anchor, directory marker and line terminator, not domain constants
    return b"/" + kept + ( b"/" if directory else b"" ) + b"\n"

  def _write_exclude(self, wt: Path, paths: list[str]) -> str | None:
    """
    Write the private excludes file of a worktree: the effective global excludes, then one line per path.

    Args:
      wt: Path to the worktree directory.
      paths: Paths relative to the worktree root, as git lists them unquoted.

    Returns:
      None when the file holds the rules, else a one-line failure description.
    """
    record = self._record_file(wt)
    inherited = self._global_excludes(wt)

    # guard: without the private git directory or the global rules the file would hide too much or too little
    if record is None or inherited is None:
      # waiver: one-off human-facing message
      return "could not read the excludes git applies in the worktree"

    # the global rules come first and end on a line break, so the first own line starts a line of its own
    # waiver: line terminator, not a domain constant
    if inherited and not inherited.endswith(b"\n"):
      inherited += b"\n"
    try:
      record.with_name(self._EXCLUDE).write_bytes(inherited + b"".join(self._ignore_line(path) for path in paths))
    except OSError as error:
      return f"could not write the worktree's excludes file: {' '.join(str(error).split())}"
    return None

  @staticmethod
  def exclude_file(wt: Path) -> Path | None:
    """
    Return the private excludes file written for a worktree's recorded byproducts, for git run on the job's behalf.

    Args:
      wt: Path to the worktree directory.

    Returns:
      The excludes file, or None when git cannot name the worktree's git directory or no such file was written.
    """
    record = WorktreeTaskManager._record_file(wt)

    # the file exists only when provisioning or the bootstrap recorded something untracked
    exclude = None if record is None else record.with_name(WorktreeTaskManager._EXCLUDE)
    return exclude if exclude is not None and exclude.is_file() else None

  @staticmethod
  def read_recorded_paths(wt: Path) -> set[str]:
    """
    Return the paths recorded as byproducts of a worktree's provisioning and bootstrap.

    The record holds the links `daemon.git.worktree_links` created, recorded before any bootstrap runs, together
    with the paths the bootstrap command created.

    Guarantees:
      - Fails closed: a missing git directory, a missing record or an unreadable one answers an empty set, so
        nothing is ever excused from the dirty check by a record nobody wrote.

    Args:
      wt: Path to the worktree directory.

    Returns:
      The recorded paths as git lists them unquoted, undecodable bytes kept as surrogate escapes.
    """

    # Contract:
    # `read_recorded_paths` fails closed: a missing git directory, a missing record or an unreadable one answers an
    # empty set, so nothing is ever excused from the dirty check by a record nobody wrote.

    # the record sits in the worktree's private git directory
    record = WorktreeTaskManager._record_file(wt)

    # guard: no private git directory — nothing is recorded
    if record is None:
      return set()

    # a record that is not there or cannot be read names no path
    try:
      raw = record.read_bytes()
    except OSError:
      return set()

    # the record is NUL-separated; the empty piece after the last separator is dropped
    # waiver: NUL record separator, not a domain constant
    return { os.fsdecode(entry) for entry in raw.split(b"\0") if entry }

  def remove(self, wt: Path) -> None:
    """
    Remove one job worktree, keeping its branch.

    Runs after every job outcome — success and failure alike. The branch survives as the only
    durable product; an agent's uncommitted dirt disappears with the directory. Best-effort:
    a failed removal leaves an orphan the hourly `sweep` collects.

    Guarantees:
      - Never raises, even when the underlying git removal fails; a failed removal is left
        for `sweep` to collect instead of surfacing to the caller.

    Args:
      wt: Path to the worktree directory to remove.
    """

    # Contract:
    # `remove` NEVER raises, even when the underlying git removal fails; a failed removal
    # is left for `sweep` to collect instead of surfacing to the caller.

    # the forced removal drops the directory and git's bookkeeping, the branch untouched
    # waiver: git CLI vocabulary, not a domain constant
    self._git("worktree", "remove", "--force", str(wt))

  def clear_leftover(self, job_id: str, patch_path: Path) -> bool:
    """
    Free a job's worktree slot that an earlier session left occupied, keeping its uncommitted work as a patch.

    Guarantees:
      - A `job_id` that contains a path separator or equals `.` or `..`, and a slot that resolves outside the
        worktree root, raise `WorktreeStartError` before anything is touched.
      - After a True return the job's worktree slot no longer exists, even when the leftover worktree is locked, so
        a following `create` for the same job and an existing branch succeeds; the branch tip is never moved.
      - A symbolic link in the slot, dangling or not, is never followed: only the link is removed, True is returned,
        no git command runs through it and no patch is written.
      - Uncommitted work in the leftover worktree (new, changed and binary files) is written to `patch_path` as one
        patch against the worktree's HEAD that `git apply` accepts on a fresh worktree of the same branch; no
        patch file is written when there is no such work or when the directory is not a linked worktree of this
        manager's repository.
      - The patch is never written over an existing file: when `patch_path` is taken, it goes to the first free
        sibling named `<stem>-<n><suffix>`, with `n` counting up from 2.
      - The primary checkout's index, working tree and stash are never touched.
      - A failure to save the patch never stops the clearing: a git or write failure writes one line to stderr that
        names the job and states that no copy was kept, and the clearing continues. Once the slot is accepted, only
        a directory still present after the removal raises `WorktreeStartError`.
      - An empty slot returns False and writes nothing.

    Notes:
      - Deletes the leftover directory and drops git's registration of it, unlocking a locked worktree first; the
        job's branch is kept.
      - A symbolic link in the slot is only unlinked; the directory it points at is left untouched.
      - Writes a patch file only when the leftover holds uncommitted work, never over an existing file.
      - Writes one line to stderr when the uncommitted work could not be saved because of a git or write failure.
      - Runs git commands inside the leftover worktree and in the primary checkout.

    Args:
      job_id: Job identifier; names the worktree directory.
      patch_path: Preferred file for the uncommitted work; when it is taken, the patch goes to the first free
        numbered sibling instead.

    Returns:
      True when a directory occupied the slot and was removed, False when the slot was empty.

    Raises:
      WorktreeStartError: When `job_id` does not name one plain slot, when the slot resolves outside the worktree
        root, or when the directory is still in place after the removal.
    """

    # Contract:
    # A `job_id` that contains a path separator or equals `.` or `..`, and a slot that resolves outside the worktree
    # root, raise `WorktreeStartError` before anything is touched.

    # Contract:
    # After `clear_leftover` returns True, the job's worktree slot NO LONGER exists, even when the leftover worktree
    # is locked, so a following `create` for the same job on the same existing branch succeeds; the branch tip is
    # never moved.

    # Contract:
    # A symbolic link in the slot, dangling or not, is NEVER followed: only the link is removed, True is returned,
    # no git command runs through it and no patch is written.

    # Contract:
    # Uncommitted work in the leftover worktree, new, changed and binary files included, is written to `patch_path`
    # as one patch against the worktree's HEAD that `git apply` accepts on a fresh worktree of the same branch.
    # No patch file is written when there is no such work or when the directory is not a linked worktree of this
    # manager's repository.

    # Contract:
    # The patch is NEVER written over an existing file: when `patch_path` is taken, it goes to the first free
    # sibling named `<stem>-<n><suffix>`, with `n` counting up from 2.

    # Contract:
    # The primary checkout's index, working tree and stash are NEVER touched.

    # Contract:
    # A failure to save the patch NEVER stops the clearing: a git or write failure writes one line to stderr that
    # names the job and states that no copy was kept, and the clearing continues. Once the slot is accepted, only
    # a directory still present after the removal raises `WorktreeStartError`.

    # Contract:
    # An empty slot returns False and writes nothing.

    # Domain(runtime.job-execution):
    # # Uncommitted work is kept, not continued
    # Work that never reached a commit is not continued by the runtime; it is kept for the operator.
    # An isolated job runs in its own worktree on a job branch. When its session is killed, the worktree
    # stays behind holding whatever the session had not committed. The uncommitted work of a session the
    # runner itself stops, at its time limit or spend limit, is saved as one patch in the job's bundle
    # right when it is stopped, before the worktree is removed. The saving on the retry covers a session
    # that died without the runner stopping it: there the uncommitted work is saved the same way and the
    # worktree is recreated from the branch, so the retry starts from committed work only.
    # The runtime never applies the patch; it is there for the operator.
    # This is why a session is told to commit after each finished piece of work: a stopped session keeps
    # only what it committed.

    # guard: an id that is not one plain name would put the slot outside the worktree root
    if os.sep in job_id or "/" in job_id or job_id in ( ".", self._PARENT_SEGMENT ):
      raise WorktreeStartError(f"job id {job_id!r} does not name a worktree slot")

    # the slot the job's worktree takes
    wt = self.path_for(job_id)

    # guard: nothing occupies the slot, not even a dangling link — there is nothing to keep or remove
    if not wt.exists() and not wt.is_symlink():
      return False

    # guard: a link in the slot is never followed — git run through it would reach whatever it points at, so only
    # the link itself goes
    if wt.is_symlink():
      wt.unlink()
      return True

    # guard: a slot that resolves outside the worktree root is not this manager's to touch
    if wt.resolve().parent != self._root.resolve():
      raise WorktreeStartError(f"leftover worktree {wt} resolves outside {self._root}")

    # the uncommitted work is kept before the directory goes; a failure to keep it does not stop the clearing
    self._save_leftover(wt, job_id, patch_path)

    # a lock would keep the worktree's registration through the removal and the prune; the worktree is removed with
    # its bookkeeping, and a directory git does not know as a worktree is deleted outright and any registration left
    # pointing at it is pruned
    # waiver: git CLI vocabulary, not a domain constant
    self._git("worktree", "unlock", str(wt))
    self.remove(wt)
    if wt.exists():
      shutil.rmtree(wt, ignore_errors = True)
      # waiver: git CLI vocabulary, not a domain constant
      self._git("worktree", "prune")

    # guard: the directory survived — a worktree cannot be added in its place
    if wt.exists():
      raise WorktreeStartError(f"leftover worktree {wt} could not be removed")
    return True

  def keep_uncommitted(self, job_id: str, patch_path: Path) -> None:
    """
    Keep the uncommitted work of a job's worktree as a patch, leaving the worktree in place.

    Notes:
      - Stages the worktree's changes in the worktree's own index; the primary checkout is left alone.
      - Writes a patch file only when the worktree holds uncommitted work, never over an existing file: a taken
        `patch_path` sends the patch to the next free numbered sibling.
      - Writes one line to stderr when the work could not be saved because of a git or write failure.

    Args:
      job_id: Job identifier; names the worktree directory.
      patch_path: Preferred file for the patch; nothing is written when the slot is empty, holds a symbolic link,
        resolves outside the worktree root, is not a linked worktree of this repository, or holds no uncommitted
        work.
    """
    # guard: an id that is not one plain name would put the slot outside the worktree root
    if os.sep in job_id or "/" in job_id or job_id in ( ".", self._PARENT_SEGMENT ):
      return

    # the slot the job's worktree takes
    wt = self.path_for(job_id)

    # guard: an empty slot or a link is never read — git run through a link would reach whatever it points at
    if wt.is_symlink() or not wt.is_dir():
      return

    # guard: a slot that resolves outside the worktree root is not this manager's to read
    if wt.resolve().parent != self._root.resolve():
      return

    # the same saving the next claim's clearing would do, while the directory still stands
    self._save_leftover(wt, job_id, patch_path)

  def _is_own_linked_worktree(self, wt: Path) -> bool:
    """
    Decide whether a directory is the root of a linked worktree of this manager's repository.

    Args:
      wt: Path to the directory, already known to be no link and to sit directly under the worktree root.

    Returns:
      True when git run in the directory works in a worktree of its own, whose shared git directory is this
      repository's; False otherwise, a git failure included.
    """
    # where git finds the repository's shared git directory, from the primary checkout and from the directory
    # waiver: git CLI vocabulary and stdlib decode-error mode, not domain constants
    own_common = self._git("rev-parse", "--git-common-dir", errors = "surrogateescape")
    # waiver: git CLI vocabulary, not domain constants
    asked = ( "--show-toplevel", "--git-dir", "--git-common-dir" )
    # waiver: git CLI vocabulary and stdlib decode-error mode, not domain constants
    found = self._git("rev-parse", *asked, cwd = wt, errors = "surrogateescape")

    # guard: git cannot answer for one side — the directory is not taken for a worktree
    if own_common.returncode != 0 or found.returncode != 0:
      return False

    # one line of the answer per value asked for
    lines = found.stdout.splitlines()

    # guard: an answer of an unexpected shape is not taken for a worktree
    if len(lines) != len(asked):
      return False

    # git prints the git directories relative to where it ran, or absolute
    toplevel, git_dir, common_dir = ( ( wt / line ).resolve() for line in lines )

    # a linked worktree is its own top level, keeps a git directory apart from the shared one, and shares this
    # repository's
    return (toplevel == wt.resolve() and git_dir != common_dir
            and common_dir == ( self._repo / own_common.stdout.strip() ).resolve())

  @staticmethod
  def find_free_path(path: Path) -> Path:
    """
    Return the given path, or the first sibling `<stem>-<n><suffix>` from 2 upwards, that names no existing file.

    Args:
      path: The preferred path.

    Returns:
      A path no file occupies at the time of the call.
    """
    # the preferred name first, then numbered siblings until one is free
    candidate, number = path, 2
    while candidate.exists() or candidate.is_symlink():
      candidate = path.with_name(f"{path.stem}-{number}{path.suffix}")
      number += 1
    return candidate

  def _save_leftover(self, wt: Path, job_id: str, patch_path: Path) -> None:
    """
    Write the uncommitted work of a worktree, new and binary files included, as one patch against its HEAD.

    Notes:
      - Stages the worktree's changes in the worktree's own index; the primary checkout is left alone.
      - Never raises on a git or write failure; such a failure writes one line naming the job to stderr instead.
      - Never overwrites an existing file: a taken `patch_path` sends the patch to the next free numbered sibling.

    Args:
      wt: Path to the worktree directory.
      job_id: Job identifier, named in the failure line.
      patch_path: Preferred file for the patch; nothing is written when there is no work, the directory is not a
        linked worktree of this repository, or git or the write fails.
    """
    # guard: a directory that is not a linked worktree of this repository has no index of its own — git run there
    # would reach another checkout
    if not self._is_own_linked_worktree(wt):
      return

    # the recorded byproducts of provisioning and the bootstrap are not the session's work
    exclude = self.exclude_file(wt)
    # waiver: git CLI vocabulary, not a domain constant
    options = () if exclude is None else ( "-c", f"core.excludesFile={exclude}" )

    # every change, new files included, is staged in the worktree's own index
    # waiver: git CLI vocabulary, not a domain constant
    staged = self._git(*options, "add", "-A", cwd = wt)

    # guard: what could not be staged cannot be diffed — no patch is written, and the loss is said
    if staged.returncode != 0:
      self._report_lost_leftover(job_id, staged.stderr)
      return

    # the staged work is taken as one binary-safe diff against the worktree's HEAD
    # waiver: git CLI vocabulary, not a domain constant
    diff = subprocess.run([ "git", "diff", "--cached", "--binary", self._HEAD ], cwd = str(wt),
                          capture_output = True, check = False)

    # guard: git failed — no patch is written, and the loss is said
    if diff.returncode != 0:
      # waiver: stdlib codec name and decode-error mode, not domain constants
      self._report_lost_leftover(job_id, diff.stderr.decode("utf-8", errors = "replace"))
      return

    # guard: there is no uncommitted work — nothing to keep
    if not diff.stdout:
      return

    # the patch lands beside the job's other records, never over an earlier copy; a write failure is said
    try:
      self.find_free_path(patch_path).write_bytes(diff.stdout)
    except OSError as error:
      self._report_lost_leftover(job_id, str(error))

  @staticmethod
  def _report_lost_leftover(job_id: str, detail: str) -> None:
    """
    Write one stderr line saying that no copy of a job's leftover uncommitted work was kept.

    Args:
      job_id: Job identifier the line names.
      detail: The failure's own text; only its last line is kept.
    """
    # one line, the failure's last line as its cause
    cause = ( detail.strip().splitlines() or [ "unknown failure" ] )[-1]
    sys.stderr.write(f"worktree: job {job_id}: no copy of the leftover uncommitted work was kept: {cause}\n")

  def sweep(self) -> list[str]:
    """
    Clear the worktree root of the directories that crashed runs left behind.

    Every directory under the worktree root counts as a leftover, because a live worktree
    exists only inside one synchronous run and a sweep never overlaps it. A worktree that
    git refuses to remove stays in place, and a directory that cannot be deleted never
    stops the sweep from reaching the others.

    Notes:
      - Deletes the leftover directories, uncommitted work in them included. A symbolic
        link under the root is only unlinked, never followed.
      - A directory that git refuses to remove and does not know as a worktree is deleted
        by the sweep itself, but only when git could list the worktrees.
      - Writes one incident to the error ledger for each locked worktree left in place.
      - Closes, as `gone`, every open locked-worktree incident whose directory is no longer under the worktree
        root, also when the root is absent and also when the sweep then raises for undeletable directories.

    Returns:
      The paths of the directories that were removed.

    Raises:
      OSError: If any directory could not be deleted; raised after the whole root has been
        walked, and the message names every such directory.
    """

    # Domain(runtime.job-execution):
    # # Exhaustive orphan sweep
    # Every directory found under the worktree root is treated as an orphan without further
    # inspection: an isolated job's worktree exists only for the length of one synchronous
    # run, and the runtime never starts a second run while a sweep is in progress, so nothing
    # under that root can ever be a worktree still in active use at the moment a sweep walks it.
    # Git is asked to remove each orphan together with its registration, uncommitted work
    # included. What happens when git refuses depends on what the directory is. A directory
    # that git does not know as a worktree is removed by the sweep itself. A worktree that
    # someone locked stays in place: the runtime never locks a worktree, so a lock is a
    # person's deliberate act and is respected, and the error ledger receives one incident
    # about that worktree so the operator sees it is still there. Any other worktree that git
    # refuses to remove also stays in place.
    # The sweep deletes by hand only when it could read the list of the repository's worktrees.
    # Without that list nothing tells a plain directory from a worktree, so nothing that git
    # refused is deleted: the sweep fails toward keeping what it cannot identify.
    # A symbolic link found under the worktree root is only removed itself and never followed:
    # the directory it points at lies outside the sweep's reach and is never touched.
    # A directory that cannot be deleted does not stop the sweep. Every other directory is
    # still handled, and only then is the failure reported, naming each directory left behind.

    # waiver: git CLI vocabulary, not a domain constant
    self._git("worktree", "prune")
    removed: list[str] = []

    # guard: worktree root absent — nothing to sweep, and no locked leftover is there any more
    if not self._root.is_dir():
      self._close_gone_locked_leftovers()
      return removed

    # the worktrees git knows, read once, tell a refused worktree from a directory that never was one
    known = self._read_registered_worktrees()
    failures: list[str] = []

    # every directory left under the root is taken for a leftover worktree
    for child in self._root.iterdir():
      # guard: only directories are worktrees
      if not child.is_dir():
        continue

      # a symbolic link is never followed: only the link goes, the directory it points at stays
      if child.is_symlink():
        child.unlink()
        removed.append(str(child))
        continue

      # git is asked to remove the worktree and its registration, uncommitted work included
      # waiver: git CLI vocabulary, not a domain constant
      done = self._git("worktree", "remove", "--force", str(child))

      # git removed the worktree, so its path joins the answer
      if done.returncode == 0:
        removed.append(str(child))
        continue

      # guard: without git's list no refused directory can be told from a worktree, so none is deleted by hand
      if known is None:
        continue
      registered, locked = known

      # a worktree someone locked stays where it is, and the ledger tells the operator it is there
      if child.resolve() in locked:
        self._record_locked_leftover(child)
        continue

      # guard: any other worktree git refused stays in place
      if child.resolve() in registered:
        continue

      # git refused a directory it does not know as a worktree, so the sweep removes it itself; a failure is
      # kept for the end, so one stuck directory never stops the walk
      try:
        shutil.rmtree(child)
      except OSError as error:
        failures.append(f"{child}: {error}")
        continue
      removed.append(str(child))

    # a locked worktree that is no longer there closes its incident, whatever else the walk met
    self._close_gone_locked_leftovers()

    # guard: every directory the sweep could not delete is reported at once, after the walk is complete
    if failures:
      raise OSError("worktree sweep could not remove: " + "; ".join(failures))
    return removed

  def _read_registered_worktrees(self) -> tuple[set[Path], set[Path]] | None:
    """
    List the worktrees git knows for this repository and the ones among them that are locked.

    Returns:
      A pair of sets of resolved worktree paths: every registered worktree, and the locked ones; None when git
      cannot list the worktrees.
    """
    # git's own bookkeeping, one block of lines per worktree
    # waiver: git CLI vocabulary and stdlib decode-error mode, not domain constants
    listing = self._git("worktree", "list", "--porcelain", errors = "surrogateescape")

    # guard: git cannot list the worktrees — the caller is told it does not know
    if listing.returncode != 0:
      return None

    # a `worktree` line opens a block, and a `locked` line in that block marks it locked
    registered: set[Path] = set()
    locked: set[Path] = set()
    current: Path | None = None
    for line in listing.stdout.splitlines():
      # waiver: git porcelain vocabulary, not domain constants
      if line.startswith("worktree "):
        current = Path(line[len("worktree "):]).resolve()
        registered.add(current)
      # waiver: git porcelain vocabulary, not domain constants
      elif current is not None and ( line == "locked" or line.startswith("locked ") ):
        locked.add(current)
    return registered, locked

  def _close_gone_locked_leftovers(self) -> None:
    """
    Close the incident of every locked worktree that is no longer under the worktree root.

    Notes:
      - Closes each such open incident of this repository as `gone`; an incident whose directory is still under the
        root, or that is not open, is left as it is.
    """

    # Domain(runtime.incidents):
    # # A locked leftover's incident closes with the directory
    # A locked worktree the sweep leaves in place is reported once, and the incident stays open while the
    # directory is there. Once the directory is gone, unlocked and swept or removed by hand, the incident closes.

    prefix = f"{self._SWEEP_LOCKED_PREFIX}{self._repo.name}/"
    for row in error_ledger.read_incidents(self._repo, state = IncidentState.OPEN):
      key = str(row.get(IncidentKey.INCIDENT) or "")

      # guard: only a locked-leftover incident whose directory has left the root
      if not key.startswith(prefix) or (self._root / key[len(prefix):]).exists():
        continue
      error_ledger.resolve(self._repo, key, resolution = IncidentResolution.GONE,
                           kind = IncidentKind.WORKTREE_TASK_ERROR, actor = IncidentActor.DAEMON)

  def _record_locked_leftover(self, worktree: Path) -> None:
    """
    Record in the error ledger that a locked worktree was left under the worktree root.

    Notes:
      - Opens one incident for each locked directory, identified by the repository name
        and the directory name.

    Args:
      worktree: Path of the locked worktree directory.
    """
    # one incident per locked directory, so each one is seen and resolved on its own
    error_ledger.record(self._repo, {
      IncidentKey.INCIDENT: f"{self._SWEEP_LOCKED_PREFIX}{self._repo.name}/{worktree.name}",
      IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.WORKTREE_TASK_ERROR, IncidentKey.SEVERITY: IncidentSeverity.ERROR,
      # waiver: error-ledger cause token, not an internal key
      IncidentKey.CAUSE: "sweep_locked",
      IncidentKey.ACTOR: IncidentActor.DAEMON,
      IncidentKey.DETAIL: f"locked worktree left in place: {worktree}",
    })
