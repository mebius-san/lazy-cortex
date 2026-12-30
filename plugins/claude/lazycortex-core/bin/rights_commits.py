"""
Search of git commits for the files that grant rights.

These files are the operator's, one set per machine, and git never tracks them. A commit that tracks one would put its
own text in the place of the operator's as soon as a checkout moves onto it, so every place that moves a checkout asks
this module first.
"""
from __future__ import annotations

import functools
import subprocess
import unicodedata
from pathlib import PurePosixPath

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from rights_guard import CHECKOUT_FILES  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# How git names a folder among the entries of a tree
_TREE = "tree"
# The characters a file system may leave out when it compares names
_IGNORABLE = dict.fromkeys([ *range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x206A, 0x2070), 0xFEFF ])
# How many commits are remembered as judged
_JUDGED_MAX = 512



# ----------------------------------------------------------------------------------------
class RightsFileCommitError(Exception):
  """
  Refusal of a commit that tracks a file rights are read from.

  Attributes:
    commit: Full hash of the last commit that changed the path, as seen from the refused ref.
    path: Repository-relative path, spelled as git tracks it.
  """

  def __init__(self, commit: str, path: str) -> None:
    """
    Name the commit and the path the refusal is about.

    Args:
      commit: Full hash of the commit to look at.
      path: Repository-relative path, spelled as git tracks it.
    """

    # the message names both, so a caller that only prints it says enough
    super().__init__(f"commit {commit} tracks {path}, a file only the operator of this machine may write")

    # what the operator has to look at
    self.commit: str = commit
    self.path: str = path


def find_rights_file(repo: Path, ref: str) -> str | None:
  """
  Find a path in a commit that is, or stands in the way of, a file rights are read from.

  Any spelling of the name that a file system may treat as the same counts, whatever git tracks under it: a file, a
  link, a repository of its own or a folder. So does a link, a file or a repository of its own in the place of the
  folder that holds such a file.

  Guarantees:
    - None means the commit tracks NO spelling that a macOS or Linux file system opens as a file rights are
      read from, or that stands in the place of its folder.

  Args:
    repo: Root of the checkout.
    ref: Anything git resolves to a commit.

  Returns:
    The path as the commit tracks it, or None when the commit tracks none.

  Raises:
    subprocess.CalledProcessError: If git cannot read the ref.
  """

  # Contract:
  # None means the commit tracks NO spelling that a macOS or Linux file system opens as a file rights are read
  # from, or that stands in the place of its folder.

  # Domain(runtime.git-safety):
  # # Which tracked names count as a rights file
  # A macOS or Linux file system may treat names as one when they differ only in letter case, in how an accented
  # letter is composed, or by invisible characters. A tracked path under any such spelling would land on the
  # operator's file, so names are compared with those differences removed. Whatever git tracks under the name
  # counts: a file, a link, a nested repository or a folder. A link, a file or a nested repository tracked in
  # place of the folder that holds such a file counts too, because it takes the whole folder away.

  # waiver: git CLI vocabulary, not a domain constant
  sha = _git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{ref}^{{commit}}").strip()
  return _find_in_commit(repo, sha)


def find_checkout_rights_file(repo: Path) -> str | None:
  """
  Find such a path in what the checkout would be restored from: its last commit or its index.

  Args:
    repo: Root of the checkout.

  Returns:
    The path as git tracks it, or None when neither tracks one.

  Raises:
    subprocess.CalledProcessError: If git cannot read the last commit or the index.
  """

  # the last commit first, then what is staged on top of it: git restores a checkout from either
  # waiver: git CLI vocabulary, not a domain constant
  return find_rights_file(repo, "HEAD") or _find_staged(repo)


def _find_staged(repo: Path) -> str | None:
  """
  Find a path in the index that is, or stands in the way of, a file rights are read from.

  Args:
    repo: Root of the checkout.

  Returns:
    The path as the index tracks it, cut to the folder and file names, or None.

  Raises:
    subprocess.CalledProcessError: If git cannot list the index.
  """

  # waiver: git CLI vocabulary, not a domain constant
  names = _git(repo, "ls-files", "-z", "--full-name", ":/", errors = "surrogateescape").split("\0")
  for rel in CHECKOUT_FILES:
    folder, name = map(_fold, PurePosixPath(rel).parts)
    for spelled in names:
      # a tracked path takes the folder's place when it is the folder's own name, and the file's when it begins so
      parts = [ _fold(part) for part in spelled.split("/") ]
      if parts in ( [ folder ], [ folder, name, *parts[2:] ] ):
        return "/".join(spelled.split("/")[:2])
  return None


def refuse_rights_files(repo: Path, *refs: str) -> None:
  """
  Refuse the first of the refs whose commit tracks a file rights are read from.

  Guarantees:
    - A caller that moves a checkout MUST ask before the move, and MUST move to the very commit that was judged,
      NEVER to a name that may point elsewhere by then.

  Args:
    repo: Root of the checkout.
    refs: Anything git resolves to a commit, judged in the order given.

  Raises:
    RightsFileCommitError: If a ref's commit tracks such a path; it names the path and the last commit that changed
      it.
    subprocess.CalledProcessError: If git cannot read a ref.
  """

  # Contract:
  # A caller that moves a checkout MUST ask before the move, and MUST move to the very commit that was judged, NEVER
  # to a name that may point elsewhere by then.

  # Domain(runtime.git-safety):
  # # A commit that tracks a rights file is never taken
  # The files that grant rights are the operator's, one set per machine, and git never tracks them. A commit that
  # tracks one would put its own text in the place of the operator's as soon as a checkout moved onto it, so a push
  # to the repository could give itself any rights on the machine. Moving a checkout off such a commit would in turn
  # delete the file.
  # No unattended step therefore takes such a commit: not a pull, not a switch of branch, not a job's new working
  # copy, not a merge into a job's branch. None publishes it either, and no cleanup restores files of a checkout
  # whose last commit or index tracks such a path. Of the history that arrives from the remote only the tip is
  # judged, so a removal pushed on top makes it acceptable. Commits that wait to be published are judged one by one.

  for ref in refs:
    # guard: a commit that tracks no such file may be taken
    if (path := find_rights_file(repo, ref)) is None:
      continue

    # the commit that brought the path in is the one to look at, not the tip it was met on
    # waiver: git CLI vocabulary, not a domain constant
    commit = _git(repo, "log", "-1", "--no-show-signature", "--format=%H", ref, "--", f":(top,literal){path}")
    # waiver: git CLI vocabulary, not a domain constant
    met = commit or _git(repo, "rev-parse", f"{ref}^{{commit}}")
    raise RightsFileCommitError(met.strip(), path)


# opt: a commit never changes, so its answer holds for the life of the process; the key is the full hash, never a ref
@functools.lru_cache(maxsize = _JUDGED_MAX)
def _find_in_commit(repo: Path, sha: str) -> str | None:
  """
  Find the offending path in one commit.

  Args:
    repo: Root of the checkout.
    sha: Full hash of the commit.

  Returns:
    The path as the commit tracks it, or None.

  Raises:
    subprocess.CalledProcessError: If git cannot read the commit.
  """

  for rel in CHECKOUT_FILES:
    folder, name = map(_fold, PurePosixPath(rel).parts)

    # the folder may be tracked under several spellings, and a file system may take all of them for one folder
    for kind, oid, spelled in _read_tree(repo, sha):
      # guard: another entry of the root
      if _fold(spelled) != folder:
        continue

      # guard: a link, a file or a repository of its own in the folder's place takes the whole folder away
      if kind != _TREE:
        return spelled

      # any entry under the file's name counts, whatever it is
      for _kind, _oid, inner in _read_tree(repo, oid):
        if _fold(inner) == name:
          return f"{spelled}/{inner}"
  return None


def _read_tree(repo: Path, tree: str) -> list[tuple[str, str, str]]:
  """
  List the direct entries of one git tree.

  Args:
    repo: Root of the checkout.
    tree: Anything git resolves to a tree.

  Returns:
    One `(kind, object id, name)` tuple per entry, in git's order.

  Raises:
    subprocess.CalledProcessError: If git cannot read the tree.
  """

  entries = []
  # waiver: git CLI vocabulary, not a domain constant
  for line in _git(repo, "ls-tree", "-z", "--full-tree", tree).split("\0"):
    # guard: the listing ends with an empty record
    if not line:
      continue
    meta, _tab, name = line.partition("\t")
    _mode, kind, oid = meta.split(" ")
    entries.append(( kind, oid, name ))
  return entries


def _fold(name: str) -> str:
  """
  Reduce a file name to the form under which a file system may treat two names as one.

  Args:
    name: File or folder name.

  Returns:
    The name without ignorable characters, case-folded and decomposed.
  """

  # a file system that ignores letter case and the spelling of accents opens one file under all these names
  text = name.translate(_IGNORABLE)
  # waiver: the stdlib's own names of the Unicode forms, which its signature takes only as literals
  return unicodedata.normalize("NFD", unicodedata.normalize("NFD", text).casefold())


# waiver: stdlib decode-error mode, not a domain constant
def _git(repo: Path, *args: str, errors: str = "surrogateescape") -> str:
  """
  Run one git command in the checkout and return what it printed.

  Args:
    repo: Root of the checkout.
    args: Arguments after `git`.
    errors: Decode-error mode for the output.

  Returns:
    The standard output, decoded as UTF-8 with line ends kept as git wrote them.

  Raises:
    subprocess.CalledProcessError: If git exits with a non-zero status.
  """

  # taken as bytes and decoded here: text mode would turn a carriage return inside a name into a line feed
  output = subprocess.run([ "git", *args ], cwd = repo, check = True, capture_output = True).stdout
  return output.decode("utf-8", errors = errors)
