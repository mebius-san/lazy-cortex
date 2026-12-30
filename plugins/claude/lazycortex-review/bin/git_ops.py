"""Local-only git operations for lazy-review.

The module's surface is intentionally narrow: every public function
either reads the local repository's history for one file, writes
exactly one local commit carrying a single `Doc-Review-Phase` trailer
under a caller-supplied git author identity, or (`author_flags`) builds
the per-call identity flags such a commit is made with. The module NEVER touches
the remote (no push / pull / fetch / rebase / reset --hard) — that is
`lazycortex-core`'s job, run around every routine tick.

Commit functions all share the same shape:

- They expect the working tree to already reflect the desired state
  (mutated by `body.py` / `banner.py`).
- They commit under an explicit pathspec, never the shared index as a
  whole: the path argument, plus the extra paths and icon repaints that
  `commit_mechanical` folds in. Every path is taken literally, never as a
  pattern.
- The commit subject is taken from the `message` argument verbatim;
  the `Doc-Review-Phase` trailer is appended in the commit body,
  separated by a blank line.
- The author identity for the commit is set per-call via the `-c`
  flag so concurrent commits under different bot identities don't
  fight over `git config`.

Trailer format — every commit carries exactly one `Doc-Review-Phase`
trailer:

    Doc-Review-Phase: <phase>

Phases used by each commit kind:

- :func:`commit_mechanical` — phase `mechanical`. Used for bootstrap,
  banner-tick, scaffold-strip commits, and the coordinator's own
  `# History` / question / command writes.
- :func:`commit_final` — phase `finalize`.

:func:`read_history_for_file` returns most-recent-first list of commit records
with the parsed trailer.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import atomic_io as _atomic_io  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from errors import GitOpsError  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from keys import BotIdentity, JobKey, Paths, Phase, Plugin, Trailer  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import review_locator  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from review_termination_hold import TerminationHold, WorkerTerminated  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping, Sequence


# A trailer line the way this plugin writes it: a space after the colon.
_TRAILER_RE = re.compile(r"^([A-Za-z][\w-]*):\s+(.*)$")

# A trailer line the way git reads it: any case, and no whitespace required after the colon.
_GIT_TRAILER_RE = re.compile(r"^([A-Za-z][\w-]*):\s*(.*)$")

# One `git log` record: sha, author name, author email, subject and full body, NUL-separated and
# closed by a record separator.
_GIT_LOG_FORMAT = "%H%x00%an%x00%ae%x00%s%x00%B%x1e"

# The directory holding this plugin's own tree, where a development checkout keeps the sibling plugins.
_SIBLING_BASE = Path(__file__).resolve().parents[2]

# The entry kinds of git's machine-readable status that describe a tracked file, each with the number of
# space-separated fields standing before the path: a changed file, a renamed or copied one, an unmerged one.
_STATUS_RENAMED = "2"
_STATUS_FIELDS_BEFORE_PATH = { "1": 8, _STATUS_RENAMED: 9, "u": 10 }

# How git's undecodable output bytes are read when the output is messages: replaced, so odd output never raises.
_DECODE_MESSAGES = "replace"

# How git's undecodable output bytes are read when the output is path names: escaped, so a name whose bytes are
# not UTF-8 text comes back the way the filesystem layer decodes it.
_DECODE_PATHS = "surrogateescape"

# Git's per-path magic prefix that makes one path argument a literal name. A git call that can run a hook marks its
# paths with it; the global `--literal-pathspecs` option would reach the hook's environment.
_LITERAL_MAGIC = ":(literal)"


# -------------------------------------------------------- data structures


@dataclass
class CommitRecord:
  """
  Single commit entry returned by `read_history_for_file`.

  Callers inspect the parsed trailers to classify each commit by phase and expert without
  re-running git commands.

  Attributes:
    sha: Full 40-character commit SHA.
    author_name: Git author name as recorded in the commit.
    author_email: Git author email as recorded in the commit.
    subject: First line of the commit message.
    body: Full commit message body including the subject line.
    trailers: Parsed key-value trailers from the commit body, keyed by trailer name.
  """

  sha: str
  author_name: str
  author_email: str
  subject: str
  body: str
  trailers: dict[str, str] = field(default_factory = dict)


# ----------------------------------------------------------- internals


def _run_git(
    repo: Path,
    *args: str,
    env: Mapping[str, str] | None = None,
    capture: bool = True,
    errors: str = _DECODE_MESSAGES,
) -> str:
  """
  Run a `git` command against `repo` and return its stripped stdout.

  Args:
    repo: Absolute path to the repository root.
    args: Positional `git` arguments, in order.
    env: Extra environment variables to overlay on the current process environment.
    capture: Whether to capture stdout/stderr; when `False`, output is inherited.
    errors: How output bytes that are not UTF-8 text are decoded by this function itself: replaced for messages (the
      default), or kept as surrogate escapes when the caller reads paths.

  Returns:
    The command's stdout, decoded by this function and stripped of surrounding whitespace. A listed name comes back
    exactly as git wrote it: a carriage return inside it stays a carriage return.

  Raises:
    GitOpsError: If the `git` command exits with a non-zero status.
  """
  # the output is captured as bytes and decoded here: text mode would turn a carriage return inside a listed name
  # into a line feed
  try:
    proc = subprocess.run(
        [ "git", "-C", str(repo), *args ],
        check = True,
        capture_output = capture,
        env = { **os.environ, **(env or {}) },
    )
  except subprocess.CalledProcessError as error:
    raise GitOpsError(
        f"git command failed: {' '.join(args)}\n"
        f"  stdout: {_decode(error.stdout, errors)!r}\n  stderr: {_decode(error.stderr, errors)!r}"
    ) from error
  return (_decode(proc.stdout, errors) or "").strip()


def _decode(raw: bytes | None, errors: str) -> str | None:
  """
  Decode captured git output as UTF-8 text without translating any line ending.

  Args:
    raw: The captured bytes, or `None` when the stream was not captured.
    errors: How bytes that are not UTF-8 text are decoded, as `bytes.decode` names the modes.

  Returns:
    The decoded text, with every carriage return and line feed kept as it was; `None` when the stream was not
    captured.
  """
  return None if raw is None else raw.decode("utf-8", errors = errors)


def _build_message(
    subject: str,
    trailers: Sequence[tuple[str, str]],
) -> str:
  """
  Assemble a commit message from a subject line and trailer key-value pairs.

  Args:
    subject: Commit subject line.
    trailers: Trailer key-value pairs appended after a blank line separating them from the subject.

  Returns:
    The formatted commit message, terminated by a newline.
  """

  # Domain(review.lifecycle):
  # # Commit phase vocabulary
  # Every commit the review loop itself makes carries exactly one phase token recording which
  # step of the review cycle produced it; the operator's own opt-in and stop commits are plain
  # operator commits and carry none. A mechanical commit — bootstrap, a banner repaint,
  # a scaffold strip, the coordinator's own history and command writes — carries no writer
  # identity, since no round advanced. A finalize commit closes the cycle and carries no
  # writer identity either. Whatever its kind, every commit the loop makes carries a phase
  # token naming what kind of commit it is.

  # subject first, then the phase trailer set off by a blank line
  parts = [subject]
  if trailers:
    parts.append("")  # blank line separating body from trailers
    for key, val in trailers:
      parts.append(f"{key}: {val}")
  return "\n".join(parts) + "\n"


def author_flags(author: Mapping[str, str]) -> list[str]:
  """
  Return git `-c` config overrides for a one-shot commit under the named identity.

  Args:
    author: Mapping with `name` and `email` keys for the commit author identity.

  Returns:
    List of `-c key=value` strings setting `user.name`, `user.email`, and
    `commit.gpgsign`, suitable for passing directly to a `git` invocation.
  """
  return [
      "-c", f"user.name={author.get(JobKey.NAME, BotIdentity.NAME)}",
      "-c", f"user.email={author.get(JobKey.EMAIL, BotIdentity.EMAIL)}",
      "-c", "commit.gpgsign=false",
  ]


def _literal(path: Path | str) -> str:
  """
  Mark one path argument of a git call as a literal name.

  Args:
    path: The path as the git call would pass it.

  Returns:
    The path argument with git's literal magic prefix.
  """
  return f"{_LITERAL_MAGIC}{path}"


def _add_and_commit(
    repo: Path,
    path: Path,
    *,
    author: Mapping[str, str],
    message_text: str,
    extra_paths: tuple[str, ...] = (),
) -> str:
  """
  Stage `path` and commit it — plus `extra_paths` — under an explicit pathspec.

  Args:
    repo: Absolute path to the repository root.
    path: Absolute path to the file being committed.
    author: Mapping with `name` and `email` keys for the commit author identity.
    message_text: Full commit message, trailers included.
    extra_paths: Repo-relative paths already staged by the caller, folded into the
      commit's pathspec alongside `path`; each is taken literally, never as a pattern.

  Returns:
    Full SHA of the newly created commit.
  """

  # Domain(runtime.git-safety):
  # # A review commit never snapshots the shared index
  # The checkout's index is shared with routines, expert subprocesses and the operator, so
  # whatever it holds at commit time is not the review system's to publish. A review commit
  # therefore carries exactly the document it commits plus the extra paths its caller staged
  # for it. Content anyone else has staged stays in the index, unpublished.

  # stage the document, then commit under the explicit pathspec; every path is one literal name, never a pattern,
  # marked per path so the hooks these calls run see no global pathspec option in their environment
  # a stop asked for meanwhile waits for git to finish, so git is never killed holding the index lock
  with TerminationHold.hold():
    # waiver: git CLI vocabulary
    _run_git(repo, "add", "--", _literal(path.relative_to(repo)))
    _run_git(
        repo, *author_flags(author),
        # waiver: git CLI vocabulary
        "commit", "-q", "-m", message_text,
        "--", _literal(path.relative_to(repo)), *( _literal(extra) for extra in extra_paths ),
    )
    # waiver: git CLI vocabulary
    return _run_git(repo, "rev-parse", "HEAD")


# ------------------------------------------------------- plugin resolution


def resolve_plugin_cli(name: str, *, repo: Path) -> Path:
  """
  Resolve a sibling plugin's CLI file by the plugin's name, or fail.

  Guarantees:
    - Sources explicitly requested win: the exported plugin directories and the sibling plugin tree beside this
      plugin are never shadowed by an installed copy. The current checkout's own plugin tree is never a stage of its
      own; it is read only as the sibling tree when this plugin itself runs from it, so a checkout runs the installed
      plugin unless dev sources are requested. The install used last is one recorded for this repository or the
      user; another project's install is never used.
    - When no stage resolves the CLI, the call raises `RuntimeError` naming every stage and where it looked; it
      never returns a fallback path.

  Args:
    name: The plugin's name, which is also the file name of its CLI.
    repo: Any directory inside the asking repository: its root, a subdirectory, or a linked worktree.

  Returns:
    Path of the plugin's CLI file.

  Raises:
    RuntimeError: When no stage finds the plugin, or the plugin found carries no CLI file; the message names every
      stage and where it looked, or the missing file.
  """

  # Contract:
  # Explicitly requested sources (the exported plugin directories, the sibling tree beside this plugin) are never
  # shadowed by an installed copy; the checkout's own plugin tree is NEVER a stage, so a checkout runs the installed
  # plugin unless dev sources are requested. The install used last is one recorded for this repository or the user,
  # and another project's install is NEVER used.

  # Contract:
  # When no stage resolves the CLI, the call raises `RuntimeError` naming every stage and where it looked. It NEVER
  # returns a fallback path.

  # the shared locator runs every stage; its miss names them all
  try:
    root, _stage = review_locator.plugin_root(name, repo, sibling_base = _SIBLING_BASE)
  except review_locator.PluginNotFoundError as error:
    raise RuntimeError(f"{name} CLI not resolvable: {error}") from error

  # the CLI file sits in the found root's bin directory
  cli = root / Paths.BIN_DIR / name

  # guard: a plugin root without its CLI file cannot be run
  if not cli.is_file():
    raise RuntimeError(f"{name} CLI not resolvable: {cli} is absent from the plugin root found")
  return cli


def require_core_cli(repo: Path) -> Path:
  """
  Resolve the `lazycortex-core` CLI file, or fail.

  Args:
    repo: Any directory inside the asking repository: its root, a subdirectory, or a linked worktree.

  Returns:
    Path of the core CLI file.

  Raises:
    RuntimeError: When no lookup stage finds the core plugin, or the plugin found carries no CLI file; the message
      names every stage searched, or the missing file.
  """
  return resolve_plugin_cli(Plugin.CORE, repo = repo)


def read_status(repo: Path, paths: list[Path]) -> list[str]:
  """
  Report which of the given paths git does not hold unchanged.

  Guarantees:
    - Each given path is taken literally, never as a pattern; a name that carries pattern characters says nothing
      about any other file.
    - An untracked or ignored file among the given paths is reported whatever the repository's own status settings
      say, and is named by its own path, never by an ignored folder above it.
    - A renamed file is reported under both its new path and its original path.
    - A reported name is the name as the file system spells it: a name whose bytes are not UTF-8 text comes back with
      those bytes kept as surrogate escapes (what `os.fsdecode` gives), never with a replacement character, so it
      equals the path the caller asked with.

  Args:
    repo: Absolute path to the repository root.
    paths: The paths to ask about, each taken literally.

  Returns:
    The repo-relative path of each given path that is untracked, ignored, modified, staged or deleted, plus the
    original path of a renamed file, also when it was not among the given paths; empty when every given path is
    either absent and unknown to git or tracked and unmodified. Names come back as the file system spells them
    (undecodable bytes as surrogate escapes).

  Raises:
    GitOpsError: If the `git` command exits with a non-zero status.
    OSError: If `git` cannot be launched.
  """

  # Contract:
  # Each given path is taken literally, never as a pattern; a name that carries pattern characters says nothing
  # about any other file.

  # Contract:
  # An untracked or ignored file among the given paths is reported whatever the repository's own status settings
  # say, and is named by its own path, never by an ignored folder above it.

  # Contract:
  # A renamed file is reported under both its new path and its original path.

  # Contract:
  # A reported name is the name as the file system spells it: a name whose bytes are not UTF-8 text comes back with
  # those bytes kept as surrogate escapes (what `os.fsdecode` gives), never with a replacement character, so it
  # equals the path the caller asked with.

  # each path is one literal name, never a pattern; untracked and ignored files are asked for whatever the
  # repository's own settings say, and one by one, so a file is named by its own path and not by a folder;
  # the machine format with NUL ends gives every path as it is, with no quoting, and a name whose bytes are not
  # UTF-8 text is read the way the filesystem layer decodes it
  # waiver: git CLI vocabulary
  out = _run_git(
      repo, "--literal-pathspecs", "--no-optional-locks", "status", "--porcelain=v2", "-z", "--ignored",
      "--untracked-files=all", "--", *( str(path) for path in paths ),
      errors = _DECODE_PATHS,
  )
  dirty: list[str] = []
  entries = iter(out.split("\0"))

  # every entry starts with its kind, which says how many fields stand before the path
  for entry in entries:
    kind = entry[:1]

    # an untracked or ignored file: the kind, a space, the path
    # waiver: git status v2 entry kinds
    if kind in ( "?", "!" ):
      dirty.append(entry[2:])

    # a changed tracked file, a renamed one, an unmerged one
    # waiver: git status v2 entry kinds
    elif kind in _STATUS_FIELDS_BEFORE_PATH:
      dirty.append(entry.split(" ", _STATUS_FIELDS_BEFORE_PATH[kind])[-1])

      # a rename concerns two paths: the old one follows as an entry of its own and is as changed as the new
      if kind == _STATUS_RENAMED:
        dirty.append(next(entries, ""))
  return dirty


def restore_from_head(repo: Path, path: Path) -> None:
  """
  Put one tracked file back to its committed version in the working tree.

  Guarantees:
    - The path is taken literally, never as a pattern; a name that carries pattern characters never restores any
      other file.
    - Only the working tree is written; the index is left as it is.

  Args:
    repo: Absolute path to the repository root.
    path: The file to restore.

  Raises:
    GitOpsError: If the `git` command exits with a non-zero status.
    OSError: If `git` cannot be launched.
  """

  # Contract:
  # The path is taken literally, never as a pattern; a name that carries pattern characters NEVER restores any
  # other file.

  # Contract:
  # Only the working tree is written; the index is left as it is.

  # the path is one literal name, never a pattern, marked per path so no global pathspec option reaches a hook;
  # only the working tree is written, the index is left as it is
  # waiver: git CLI vocabulary
  _run_git(repo, "restore", "--source=HEAD", "--worktree", "--", _literal(path))


def read_head(repo: Path) -> str | None:
  """
  Read the repository's newest commit.

  Args:
    repo: Absolute path to the repository root.

  Returns:
    The sha; `None` when the repository has no commit or git cannot tell.
  """
  try:
    # waiver: git CLI vocabulary
    return _run_git(repo, "rev-parse", "HEAD") or None
  except (GitOpsError, OSError):
    return None


def list_deleted(repo: Path, folder: Path, since: str) -> list[str]:
  """
  List the files of a folder that a commit of the repository holds and its newest commit no longer does.

  Args:
    repo: Absolute path to the repository root.
    folder: Absolute path to the folder, taken literally.
    since: The commit to compare with.

  Returns:
    The repo-relative paths of those files, a moved file's old path among them.

  Raises:
    GitOpsError: When git fails, also because it does not know the commit.
  """
  # waiver: git CLI vocabulary
  listing = _run_git(
      repo, "diff", "-z", "--name-only", "--no-renames", "--diff-filter=D", since, "HEAD", "--",
      _literal(folder.relative_to(repo)), errors = _DECODE_PATHS,
  )
  return [ name for name in listing.split("\0") if name ]


def read_changes(repo: Path, paths: list[Path], since: str | None) -> list[tuple[str, str, set[str]]]:
  """
  List the commits on some files with the files each of them changed.

  Args:
    repo: Absolute path to the repository root.
    paths: Absolute paths of the files, each taken literally.
    since: The commit after which the listing starts, or None for the whole history.

  Returns:
    The author address, the message body and the repo-relative paths changed among `paths` of each commit, newest
    first.

  Raises:
    GitOpsError: When git fails, also because it does not know the commit.
  """
  # waiver: git CLI vocabulary; `%x01` opens a commit, `%x02` closes its address and its message
  listing = _run_git(
      repo, "log", "-z", "--name-only", "--format=%x01%ae%x02%B%x02",
      # waiver: git revision-range syntax
      *([ f"{since}..HEAD" ] if since else []),
      "--", *( _literal(path.relative_to(repo)) for path in paths ),
      errors = _DECODE_PATHS,
  )
  changes = []

  # git puts a line break between a commit's message and its first name
  for record in listing.split("\x01")[1:]:
    email, body, names = record.split("\x02", 2)
    changes.append(( email, body, { name for entry in names.split("\x00") if (name := entry.lstrip("\n")) } ))
  return changes


def repaint_inline(repo: Path, paths: list[str]) -> list[str]:
  """
  Repaint icon frontmatter for `paths` via the obsidian plugin's `sync-paths` op.

  Lets the caller fold the repainted files into the commit it is about to make, so no separate icons
  commit and no operator-edit wake results from the repaint.

  Guarantees:
    - A stop the runtime asks for ends the repaint at once, unless the caller holds it back, and leaves the call
      as `WorkerTerminated` after the temp files the cut-short repaint left beside the given notes are cleared.

  Notes:
    - Best-effort by design: a consumer without the obsidian plugin, an unset environment,
      or a failing worker yields an empty list rather than an error.

  Args:
    repo: Absolute path to the repository root.
    paths: Repo-relative POSIX paths of the notes about to be committed.

  Returns:
    Repo-relative paths whose frontmatter the repaint actually changed; empty when the
    repaint was unavailable, failed, or changed nothing.

  Raises:
    WorkerTerminated: When the runtime asked the worker to stop.
  """

  # Contract:
  # A stop the runtime asks for ends the repaint at once, unless the caller holds it back, and leaves the call as
  # `WorkerTerminated`. Temporary files the cut-short repaint left beside the given notes MUST be cleared first,
  # so the stop leaves no untracked file there.

  # guard: nothing to repaint — skip the subprocess entirely
  if not paths:
    return []

  # guard: an obsidian CLI no stage finds means no repaint here, which is not a failure
  try:
    # waiver: sibling plugin's name per dev.plugin-boundaries § 1c, not a domain key
    cli = resolve_plugin_cli("lazycortex-obsidian", repo = repo)
  except RuntimeError:
    return []

  # run the repaint and read back which notes actually changed
  try:
    proc = subprocess.run(
        # waiver: the obsidian CLI's subcommand vocabulary, owned by lazycortex-obsidian
        [ sys.executable, str(cli), "sync-paths", *paths ],
        cwd = repo, capture_output = True, text = True, check = False, encoding = "utf-8",
        # waiver: stdlib decode-error mode, not a domain constant
        errors = "replace",
    )

    # guard: a failing worker must never block the caller's commit
    if proc.returncode != 0:
      return []
    # waiver: the obsidian CLI's JSON result vocabulary, owned by lazycortex-obsidian
    touched = json.loads(proc.stdout.strip().splitlines()[-1]).get("touched", [])
  except (OSError, ValueError, IndexError):
    return []
  except WorkerTerminated:
    # the stop killed the repaint, which may have been between its temp file and the rename
    for path in paths:
      with contextlib.suppress(OSError):
        _atomic_io.drop_leftovers(repo / path)
    raise
  return [ path for path in touched if isinstance(path, str) ]


# ----------------------------------------------------------- commit_* api


def commit_mechanical(
    repo: Path,
    path: Path,
    *,
    author: Mapping[str, str],
    message: str,
    extra_paths: tuple[str, ...] = (),
    is_repainted: bool = True,
) -> str:
  """
  Commit a mechanical edit made by the review system itself (bootstrap, banner repaint, scaffold strip).

  The commit also carries the icon repaint for the committed note when the obsidian
  plugin is available — one commit, payload and paint together — plus every path named in
  `extra_paths`: the attachments a landing put beside the document ride the document's own
  commit rather than a second one.

  Guarantees:
    - The document and every extra path are taken literally, never as a pattern: a name that carries pattern
      characters (`docs/fig?.png`) stages and commits only the file of exactly that name, never a sibling it would
      match as a pattern.

  Args:
    repo: Absolute path to the repository root.
    path: Absolute path to the document being committed.
    author: Mapping with `name` and `email` keys for the commit author identity.
    message: Commit subject, written verbatim.
    extra_paths: Repo-relative paths to commit alongside `path`; each is taken literally, never as a pattern.
    is_repainted: Whether the icon repaint runs and rides the commit.

  Returns:
    Full SHA of the new commit.
  """

  # Contract:
  # The document and every extra path are taken literally, never as a pattern: a name that carries pattern
  # characters (`docs/fig?.png`) stages and commits only the file of exactly that name, never a sibling it would
  # match as a pattern.

  # Domain(review.coordinator):
  # # Icon repaint rides the mechanical commit
  # A note's icon repaint is folded into the same commit as the mechanical edit that
  # triggered it rather than committed on its own. A separate commit would carry a foreign
  # identity the coordinator does not recognize as one of the review system's own, and an
  # unrecognized identity reads as an operator edit — waking the coordinator over a change
  # nobody made. Riding the same commit keeps the repaint invisible to wake detection.

  # fold the note's icon repaint and the landed attachments into this same commit so no
  # separate commit — and no operator-edit wake off a foreign identity — follows
  repainted = repaint_inline(repo, [str(path.relative_to(repo)), *extra_paths]) if is_repainted else []
  extras = tuple(dict.fromkeys([*extra_paths, *repainted]))

  # a stop asked for between the staging and the commit waits for both, so nothing is left staged
  with TerminationHold.hold():
    for extra in extras:
      # waiver: git CLI vocabulary
      _run_git(repo, "add", "--", _literal(extra))

    # the mechanical-phase trailer records which kind of review commit this is; whose commit it is follows its
    # author
    return _add_and_commit(
        repo, path,
        author = author,
        message_text = _build_message(message, [ ( Trailer.PHASE, Phase.MECHANICAL ) ]),
        extra_paths = extras,
    )


def commit_final(
    repo: Path,
    path: Path,
    *,
    author: Mapping[str, str],
    message: str,
    extra_paths: tuple[str, ...] = (),
) -> str:
  """
  Commit the finalized state of `path` with a `finalize` phase trailer.

  Args:
    repo: Absolute path to the repository root.
    path: Absolute path to the file being committed.
    author: Mapping with `name` and `email` keys for the commit author identity.
    message: Commit subject line.
    extra_paths: Repo-relative paths to commit alongside `path`; each is taken literally, never as a pattern. When
      the commit fails, neither they nor `path` stay staged.

  Returns:
    Full SHA of the new commit.

  Raises:
    GitOpsError: When a path cannot be staged or the commit fails.
    WorkerTerminated: When the runtime asked the worker to stop; a commit under way is finished first.
  """
  # a stop asked for between the staging and the commit waits for both, so nothing is left staged
  with TerminationHold.hold():
    try:
      for extra in extra_paths:
        # waiver: git CLI vocabulary
        _run_git(repo, "add", "--", _literal(extra))

      # the finalize-phase trailer closes the cycle
      return _add_and_commit(
          repo, path,
          author = author,
          message_text = _build_message(message, [ ( Trailer.PHASE, Phase.FINALIZE ) ]),
          extra_paths = extra_paths,
      )
    except GitOpsError:
      # the caller puts the files back, so the index must not keep them
      for extra in ( path.relative_to(repo).as_posix(), *extra_paths ):
        with contextlib.suppress(GitOpsError):
          # waiver: git CLI vocabulary
          _run_git(repo, "reset", "-q", "--", _literal(extra))
      raise


# ------------------------------------------------------- read_history_for_file


def _parse_trailers(body: str) -> dict[str, str]:
  """
  Pull trailer lines off the bottom of the commit body.

  A real trailer block is a contiguous run of `Key: value` lines at the end of the body,
  preceded by a blank line that separates them from the subject / body prose. Commits that
  are entirely trailer-shaped (a one-line subject like `add: doc`) are rejected to avoid
  misreading the subject as a trailer.

  Args:
    body: Full commit message body.

  Returns:
    Dict of trailer key-value pairs, or an empty dict when no valid trailer block is found.
  """
  return dict(_trailer_block(body, _TRAILER_RE))


def _trailer_block(body: str, pattern: re.Pattern[str]) -> list[tuple[str, str]]:
  """
  Extract the trailer block of a commit body as ordered key-value pairs.

  A valid trailer block is a contiguous run of lines matching the pattern at the end of the body, preceded by a
  blank line that follows at least one content line.

  Args:
    body: Full commit message body.
    pattern: Compiled expression whose first two groups capture the trailer key and value of one line.

  Returns:
    Pairs of key and value in the order they appear in the body, or an empty list when the body has no valid
    trailer block.
  """
  # the trailer block is the contiguous run of lines matching `pattern` at the end of the body; the walk starts at
  # the last line and steps over the blank lines a message editor leaves at the end
  lines = body.splitlines()
  idx = len(lines) - 1
  while idx >= 0 and lines[idx].strip() == "":
    idx -= 1

  # trailer-shaped lines are collected upward until the first line that is not one, so they come out last first
  collected: list[tuple[str, str]] = []
  while idx >= 0:
    match = pattern.match(lines[idx])
    if not match:
      break
    collected.append((match.group(1), match.group(2)))
    idx -= 1

  # guard: a body that ends in no trailer-shaped line has no trailer block
  if not collected:
    return []

  # guard: the block needs a blank separator before it, else the whole body is trailer-shaped prose
  if idx < 0 or lines[idx].strip() != "":
    return []

  # the block in body order
  return list(reversed(collected))


def parse_trailer_values(body: str, key: str) -> list[str]:
  """
  Parse every value recorded for a trailer key in a commit body.

  Read trailers the way git does: the key is matched case-insensitively and a space after the colon is not required.

  Args:
    body: Full commit message body.
    key: Trailer key to look up.

  Returns:
    The trimmed values of the key, or an empty list when the body has no such trailer.
  """
  # every value of `key` in the trailer block, the key compared case-insensitively, duplicates kept
  return [ val.strip() for name, val in _trailer_block(body, _GIT_TRAILER_RE) if name.lower() == key.lower() ]


def read_history_for_file(repo: Path, path: Path) -> list[CommitRecord]:
  """
  Return commits touching `path`, most recent first, following the file back through its renames.

  `path` need not exist on disk; a path no commit touched yields an empty list.

  Guarantees:
    - Commits are ordered most-recent-first.
    - The path is taken literally, never as a pattern: a name carrying pattern characters, such as `docs/fig?.md`,
      returns only the commits that touched exactly that file.
    - A file that was renamed keeps its history: the commits made under each earlier name are returned too.

  Args:
    repo: Absolute path to the repository root.
    path: Absolute path of the file, or a path relative to `repo`.

  Returns:
    List of `CommitRecord` entries in reverse-chronological order, or an empty list when no
    commits touch `path`.

  Raises:
    GitOpsError: If a `git` command fails.
    ValueError: If an absolute `path` lies outside `repo`.
  """

  # Contract:
  # Returned commits are ordered most-recent-first (reverse-chronological).

  # Contract:
  # The path is taken literally, NEVER as a pattern: a name carrying pattern characters, such as `docs/fig?.md`,
  # returns only the commits that touched exactly that file.

  # Contract:
  # A file that was renamed keeps its history: the commits made under each earlier name are returned too, so a commit
  # recorded before the rename is still found.

  # the path comes from disk, so it is one literal name, never a pattern; reading history runs no hook, so the
  # global option is safe here
  rel = str(path.relative_to(repo)) if path.is_absolute() else str(path)
  records: list[CommitRecord] = []
  start = "HEAD"
  while True:
    found = _read_records(repo, rel, start)
    records += found

    # the oldest commit of a name either created the file or renamed it from the name it had before
    earlier = _find_renamed_from(repo, found[-1].sha, rel) if found else None
    if earlier is None:
      return records
    rel, start = earlier, f"{found[-1].sha}^"


def _read_records(repo: Path, rel: str, start: str) -> list[CommitRecord]:
  """
  Read the commits that touched one path under one name.

  Args:
    repo: The repository root.
    rel: The repo-relative path, taken literally.
    start: The revision to read back from.

  Returns:
    The commits, most recent first; empty when none touched the path.

  Raises:
    GitOpsError: If `git` fails, as on a revision that does not exist.
  """
  out = _run_git(
      repo,
      # waiver: git CLI vocabulary
      "--literal-pathspecs", "log", f"--format={_GIT_LOG_FORMAT}", start,
      "--",
      rel,
  )

  # guard: no commit touches the path
  if not out:
    return []

  # records are separated by the record-separator byte (0x1e); inside one record, fields are separated by NUL (0x00)
  records: list[CommitRecord] = []
  for chunk in out.split("\x1e"):
    # waiver: the loop variable is deliberately rebound — each chunk is normalised in place before use
    chunk = chunk.strip("\n")  # noqa: PLW2901

    # guard: the record-separator split yields an empty trailing chunk — skip it rather than emit an empty record
    if not chunk:
      continue
    # waiver: inline numeric literal, not a domain constant
    parts = chunk.split("\x00", 4)

    # guard: skip records that lack all five NUL-delimited fields — a truncated chunk would unpack-crash below
    # waiver: inline numeric literal, not a domain constant
    if len(parts) < 5:
      continue
    sha, author_name, author_email, subject, body = parts
    records.append(
        CommitRecord(
            sha = sha,
            author_name = author_name,
            author_email = author_email,
            subject = subject,
            body = body,
            trailers = _parse_trailers(body),
        )
    )
  return records


def _find_renamed_from(repo: Path, sha: str, rel: str) -> str | None:
  """
  Name the path a commit renamed a file from.

  Args:
    repo: The repository root.
    sha: The commit.
    rel: The repo-relative path the file has after the commit.

  Returns:
    The repo-relative path before the commit; None when the commit did not rename the file, a copy included.

  Raises:
    GitOpsError: If `git` fails.
  """
  # waiver: git CLI vocabulary
  out = _run_git(
      repo, "diff-tree", "-r", "-M", "--diff-filter=R", "--name-status", "--no-commit-id", "-z", sha,
      errors = _DECODE_PATHS,
  )

  # each rename is three fields: its score, the old path and the new one
  fields = out.split("\x00")
  return next(( old for old, new in zip(fields[1::3], fields[2::3], strict = False) if new == rel ), None)
