"""
The weekly upkeep of the expert memory, behind the `memory-cleanup` verb.

The routine `lazy-memory.cleanup` runs it. It removes the memory of an expert that no longer has one, rebuilds the
tag index, and queues a cleaning job for each expert whose notes have a reason for it. Only that job uses a model.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import memory_state  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import settings_cli  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  BOT_EMAIL_DOMAIN, RepoDir, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from expert_runtime import dispatch_job, retire_completed_jobs  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from memory_cli import build_reflect_payload, is_persona  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from memory_runtime import regen_global_tag_file  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from reindex import reindex  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from write import WriteError, _atomic_commit_memory  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable, Iterator
  from pathlib import Path


# The dedup key of a cleaning job; it is held per expert, so an expert has at most one waiting.
_DEDUP_KEY = "memory-cleanup"
# The commit identity of the index rebuild, which belongs to no single expert.
_INDEX_IDENTITY = ( "memory.cleanup", f"memory.cleanup{BOT_EMAIL_DOMAIN}" )
# The markdown suffix of notes and tag files.
_MARKDOWN = ".md"
# The settings scope in which the local overlay counts, as it does for the runtime.
_MERGED = "merged"
# The commit subject of a memory that goes whole.
_REMOVAL_TITLE = "remove the memory of an expert that keeps none"
# The commit subject of an index rebuild.
_INDEX_TITLE = "rebuild the tag index"
# The decode-error mode that keeps every byte of a file name.
_KEEP_BYTES = "surrogateescape"
# The key of a job request that holds what the expert is asked to do.
_REQUEST_KEY = "request"
# The key of a job request that states why the job was queued.
_REASON_KEY = "reason"
# The key of a dispatch result that is there only when a new job was queued.
_QUEUED_KEY = "queue_path"
# The request of a cleaning job; the persona aspect tells how each step is done.
_REQUEST = (
  "Clean your memory per lazy-memory.persona-aspect §Cleaning: judge every note listed in `source`, drop the ones "
  "that are wrong, outdated or already said by your instructions, merge duplicates, and bring the rest to the "
  "current form. Write every change through /lazy-memory.write. When nothing needs changing, return outcome=empty."
)



# ----------------------------------------------------------------------------------------
class _Summary:
  """
  Keys of the summary the verb prints.

  Attributes:
    REMOVED: Experts whose memory was removed.
    UNREGISTERED: Memory folders whose name no expert is registered by.
    QUEUED: Experts a cleaning job was queued for.
    ERRORS: What failed, each line led by the expert's name.
  """

  # Experts whose memory was removed.
  REMOVED = "removed"
  # Memory folders whose name no expert is registered by.
  UNREGISTERED = "unregistered"
  # Experts a cleaning job was queued for.
  QUEUED = "queued"
  # What failed, each line led by the expert's name.
  ERRORS = "errors"



# ----------------------------------------------------------------------------------------
def cmd_memory_cleanup(argv: list[str]) -> int:
  """
  Run the `memory-cleanup` subcommand: remove memory nobody owns, rebuild the index, queue the cleaning jobs.

  Guarantees:
    - With unreadable settings no file, commit or job is touched, and the exit code is 1.
    - Memory is removed only for a registered expert that is not persona, and only when git holds a committed copy
      of every file in its folder; otherwise the folder stays whole.
    - A file, git or configuration error for one expert is listed in `errors` under its name and never keeps the
      others from being served.

  Args:
    argv: Argument vector after the subcommand name (optional `--cwd`).

  Returns:
    Process exit code: 0 when every step succeeded, 1 when the settings cannot be read or a step failed for some
    expert; the other experts are still served. The summary is one JSON line on stdout.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core memory-cleanup")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  repo = query_repo_root(parser.parse_args(argv).cwd)

  # Contract:
  # With unreadable settings nothing MUST be touched: no file, commit or job, and the exit code is 1.

  # guard: with unreadable settings no one can tell whose memory is still wanted, so nothing is touched
  try:
    experts = settings_cli.load_settings_section(SettingsKey.EXPERTS, cwd = repo, scope = _MERGED)
  except (OSError, ValueError) as error:
    print(f"settings-unreadable: {error}", file = sys.stderr)
    return 1

  # what the verb answers with, filled by every step below
  summary: dict[str, list[str]] = {
    _Summary.REMOVED: [], _Summary.UNREGISTERED: [], _Summary.QUEUED: [], _Summary.ERRORS: [],
  }
  owners = []

  # Contract:
  # Memory MUST be removed only for a registered expert that is not persona, and only when git holds a committed
  # copy of every file in its folder; otherwise the folder stays whole.

  # sort the folders into those removed, reported, or kept for a cleaning
  for name in _find_all_owners(repo):
    entry = experts.get(name)

    # Domain(runtime.memory):
    # # Memory of an expert that has lost it
    # An expert keeps notes only while it is set up to have a memory. When a registered expert is not, its notes
    # would never be read or corrected again, so the weekly upkeep removes them whole, together with their lines
    # in the shared index. They stay in the history. Notes with uncommitted changes are left and reported,
    # because history would not hold them. Notes under a name no expert is registered by are left too, since the
    # expert may be in the middle of a rename.

    # a name nobody is registered by is only reported
    if not isinstance(entry, dict):
      summary[_Summary.UNREGISTERED].append(name)
    elif is_persona(repo, name):
      owners.append(( name, entry ))
    else:
      try:
        _remove_memory(repo, name)
        summary[_Summary.REMOVED].append(name)
      except (WriteError, OSError) as error:
        summary[_Summary.ERRORS].append(f"{name}: {error}")

  # the index is rebuilt before anyone is asked to read it
  try:
    _rebuild_index(repo)
  except (WriteError, OSError, ValueError) as error:
    summary[_Summary.ERRORS].append(f"index: {error}")

  # Contract:
  # A file, git or configuration error for one expert MUST be listed in `errors` under its name and NEVER keeps the
  # others from being served.

  # one expert's failure never keeps the others from their cleaning
  for name, entry in owners:
    try:
      if _queue_cleaning(repo, name, entry):
        summary[_Summary.QUEUED].append(name)
    except (OSError, ValueError) as error:
      summary[_Summary.ERRORS].append(f"{name}: {error}")
  print(json.dumps(summary))
  return 1 if summary[_Summary.ERRORS] else 0


def _find_all_owners(repo: Path) -> list[str]:
  """
  List the names that have a memory folder.

  Args:
    repo: Repository root.

  Returns:
    The folder names in order; a link and a hidden folder are left out.
  """
  root = repo / memory_state.MEMORY_ROOT

  # guard: the repository keeps no expert memory
  if not root.is_dir():
    return []
  return sorted(
    path.name for path in root.iterdir()
    if path.is_dir() and not path.is_symlink() and not path.name.startswith("."))


def _remove_memory(repo: Path, expert: str) -> None:
  """
  Remove an expert's whole memory in one commit.

  Notes:
    - The expert's lines leave the shared index in the same commit, and everything remembered about its cleanings is
      dropped.

  Args:
    repo: Repository root.
    expert: Expert name.

  Raises:
    WriteError: If the folder holds anything git has no committed copy of, or git refuses a command or the commit;
      the folder is then as it was.
    OSError: If a file cannot be removed or rewritten, or the state file cannot be written.
  """
  folder = repo / memory_state.MEMORY_ROOT / expert
  rel = folder.relative_to(repo).as_posix()

  # everything that git holds no committed copy of, ignored files included
  dirty = _run_git(
    repo, [ "status", "--porcelain", "-z", "--ignored", "--untracked-files=all", "--", rel ], errors = _KEEP_BYTES)

  # guard: whatever is not committed as it stands would be lost for good
  if dirty:
    raise WriteError(f"memory-not-committed: {dirty.replace(chr(0), ' ').strip()}")

  # the committed files are the whole folder, so its topics are read from their names
  listed = _run_git(repo, [ "ls-files", "-z", "--", rel ], errors = _KEEP_BYTES)
  files = [ repo / name for name in listed.split("\0") if name ]
  topics = [ path.name.removesuffix(_MARKDOWN) for path in files if path.parent == folder / RepoDir.TAGS ]

  # the committed files go one by one, and the shared index loses the expert's lines in the same commit
  saved = _read_files([ *files, *_list_tag_files(repo) ])
  try:
    for path in files:
      path.unlink()
    shared = _regen_shared(repo, topics)
    _atomic_commit_memory(repo, expert, [ *files, *shared ], _REMOVAL_TITLE)
  except (WriteError, OSError):
    _put_back(repo, saved)
    raise
  memory_state.forget_expert(repo, expert)

  # the folders left empty go last, the deepest first; git never knew them, so one that stays harms nothing
  for left, _folders, _files in os.walk(folder, topdown = False):
    with contextlib.suppress(OSError):
      os.rmdir(left)


def _regen_shared(repo: Path, topics: list[str]) -> list[Path]:
  """
  Rebuild the shared tag files of some topics.

  Args:
    repo: Repository root.
    topics: The topics.

  Returns:
    The shared tag file of each topic, whether or not it still exists.

  Raises:
    OSError: If a tag file cannot be written or removed.
  """
  root = repo / memory_state.MEMORY_ROOT
  for topic in topics:
    regen_global_tag_file(root, topic)
  return [ root / RepoDir.TAGS / f"{topic}{_MARKDOWN}" for topic in topics ]


def _rebuild_index(repo: Path) -> None:
  """
  Rebuild the whole tag index and commit what changed.

  Args:
    repo: Repository root.

  Raises:
    WriteError: If the commit fails; every tag file is then as it was.
    OSError: If a note cannot be read or a tag file cannot be written; every tag file is then as it was.
    ValueError: If a note is not valid text or names no single topic; every tag file is then as it was.
  """
  saved = _read_files(_list_tag_files(repo))
  try:
    reindex(repo)
    paths = sorted({ *saved, *_list_tag_files(repo) })

    # the commit carries tag files only, and none at all when the index was right
    if paths:
      _atomic_commit_memory(repo, _DEDUP_KEY, paths, _INDEX_TITLE, identity = _INDEX_IDENTITY)
  except (WriteError, OSError, ValueError):
    # a half-done rebuild would leave the tree dirty, on which the daemon halts
    _put_back(repo, saved)
    raise


def _read_files(paths: Iterable[Path]) -> dict[Path, tuple[int, bytes]]:
  """
  Read files so that a failed change can be taken back.

  Args:
    paths: The files; one that does not exist is left out.

  Returns:
    The permission bits and the content by path.

  Raises:
    OSError: If a file cannot be read.
  """
  return { path: ( path.stat().st_mode, path.read_bytes() ) for path in paths if path.exists() }


def _put_back(repo: Path, saved: dict[Path, tuple[int, bytes]]) -> None:
  """
  Take a failed change back: remove the tag files it created and restore the files it changed or removed.

  Notes:
    - Needs no git command, so it works while another git process holds the index lock.

  Args:
    repo: Repository root.
    saved: The permission bits and the content by path, with every tag file that stood before the change.

  Raises:
    OSError: If a file cannot be written or removed.
  """
  for path in set(_list_tag_files(repo)) - set(saved):
    path.unlink()

  # what stood before the change stands again
  for path, (mode, content) in saved.items():
    path.parent.mkdir(parents = True, exist_ok = True)
    path.write_bytes(content)
    path.chmod(mode)


def _list_tag_files(repo: Path) -> Iterator[Path]:
  """
  Yield every tag file, the shared ones and each expert's own.

  Args:
    repo: Repository root.

  Yields:
    The tag files that exist now.
  """
  root = repo / memory_state.MEMORY_ROOT
  for holder in ( root, *(root / name for name in _find_all_owners(repo)) ):
    folder = holder / RepoDir.TAGS
    if folder.is_dir():
      yield from (path for path in folder.iterdir() if path.is_file() and path.name.endswith(_MARKDOWN))


def _queue_cleaning(repo: Path, expert: str, entry: dict) -> bool:
  """
  Queue a cleaning job for an expert whose notes have a reason for one.

  Notes:
    - The expert's finished cleaning jobs, which nobody else reads, are retired first, whether or not a new one is
      queued; a job the sandbox blocked stays and waits for the operator.

  Args:
    repo: Repository root.
    expert: Expert name.
    entry: The expert's settings entry.

  Returns:
    True when a job was queued now, False when there is no reason or one is waiting already.

  Raises:
    OSError: If the notes, the queue or the state cannot be read or written.
    ValueError: If the expert's configuration refuses the dispatch.
  """
  retire_completed_jobs(repo, expert, _DEDUP_KEY)
  reason = memory_state.find_cleanup_reason(repo, expert, entry)

  # guard: nothing to judge anew
  if reason is None:
    return False

  # the notes alone are the material: the run logs are read by the reflect pass the operator asks for
  payload = build_reflect_payload(repo, expert, days = 0)
  payload.update({ _REQUEST_KEY: _REQUEST, _REASON_KEY: reason })
  return _QUEUED_KEY in dispatch_job(repo, expert, payload, dedup_key = _DEDUP_KEY)


def _run_git(repo: Path, args: list[str], *, errors: str) -> str:
  """
  Run a git command and return what it printed.

  Args:
    repo: Repository root.
    args: The command and its arguments; paths are taken literally.
    errors: How undecodable bytes of the output are read.

  Returns:
    The output, no byte of it translated on the way.

  Raises:
    WriteError: If git refuses.
    OSError: If git cannot be started.
  """
  done = subprocess.run([ "git", "--literal-pathspecs", *args ], cwd = repo, capture_output = True, check = False)

  # guard: a refused command answers nothing
  if done.returncode != 0:
    raise WriteError(f"git-failed: git {args[0]}: {done.stderr.decode(errors = 'replace').strip()}")
  return done.stdout.decode(errors = errors)
