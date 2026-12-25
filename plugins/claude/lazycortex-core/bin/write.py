"""
lazy-memory.write worker — atomic note + tag-index regen + consolidate drops + commit.

Reads frontmatter from the body, validates, writes the note, regenerates
every touched tag file (local + global), removes the --drop notes and the
--consolidate paths, and finalizes the change with one atomic git commit under the memory-bot
identity of the expert the worker was invoked for (`memory.<expert>` / `memory.<expert>@<bot-domain>`).
The expert that called this worker does NOT commit the memory paths
itself — the subsystem owns its own git visibility.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


# resolve the shared memory_runtime helpers from this flat bin/ directory

_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from memory_runtime import (  # noqa: E402
  TAG_PREFIX, FrontmatterError, slugify, resolve_slug, validate_frontmatter,
  topic_from_tag, _iter_notes, _read_note_frontmatter,
  regen_touched_tags,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from constants import MemoryFrontmatterKey, RepoDir  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import settings_cli  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from plugin_locator import query_repo_root  # noqa: E402  # pylint: disable=import-error,wrong-import-position


class WriteError(Exception):
  """
  Refusal or failure of a memory write or removal.

  The exception message starts with a stable category prefix (e.g. `note-too-long:`) that the calling skill matches
  on to decide how to report the failure to the operator.
  """


def _parse_body_frontmatter(body: str) -> tuple[dict, str]:
  """
  Split a markdown note into its YAML frontmatter mapping and the remaining body text.

  Accepts the YAML subset used by memory notes: scalar `key: value` entries, inline list
  literals `key: [a, b]`, and block-style lists with `  - item` continuation lines.

  Args:
    body: Full note text beginning with an opening `---` frontmatter delimiter.

  Returns:
    A tuple of the parsed frontmatter dict and the body text that follows the closing
    delimiter.

  Raises:
    WriteError: If the opening or closing `---` delimiter is missing.
  """
  # guard: body must open with the YAML frontmatter delimiter
  if not body.startswith("---"):
    raise WriteError("frontmatter-invalid: body missing opening `---`")
  try:
    # waiver: inline numeric literal, not a domain constant
    end = body.index("\n---", 3)
  except ValueError as exc:
    raise WriteError("frontmatter-invalid: body missing closing `---`") from exc

  # extract the frontmatter text and the body that follows the closing delimiter
  fm_text = body[3:end].strip()
  # waiver: inline numeric literal, not a domain constant
  rest = body[end + 4:].lstrip("\n")

  # line-by-line YAML-subset parser: scalar `key: value`, inline `[a, b]`, and block lists
  fm: dict = {}
  pending_list_key: str | None = None
  for line in fm_text.splitlines():
    raw = line.rstrip()

    # blank line ends any pending block-list context
    if not raw:
      pending_list_key = None
      continue

    # block-list item belonging to the currently open key
    if raw.startswith("  - ") and pending_list_key:
      fm[pending_list_key].append(raw[4:].strip().strip('"\''))
      continue
    pending_list_key = None

    # guard: skip lines without a key:value separator
    if ":" not in raw:
      continue
    key, _, value = raw.partition(":")
    key = key.strip()
    value = value.strip()

    # inline list literal: `key: [a, b, c]`
    if value.startswith("[") and value.endswith("]"):
      inner = value[1:-1].strip()
      fm[key] = [ v.strip().strip('"\'') for v in inner.split(",") ] if inner else []
    # bare key — open block-list context for subsequent `  - ` items
    elif not value:
      fm[key] = []
      pending_list_key = key
    # scalar value — strip surrounding quotes
    else:
      fm[key] = value.strip('"\'')
  return fm, rest


def _is_safe_consolidate_path(repo: Path, target: Path) -> bool:
  """
  Report whether a consolidate target is permitted by the worker's safety policy.

  A path is safe only when it resolves to a location inside the repository's `.logs/` or
  `.memory/` tree. Unresolvable paths (broken symlinks, permission errors) are treated as
  unsafe.

  Args:
    repo: Absolute path to the repository root.
    target: Candidate consolidate target to validate.

  Returns:
    `True` if the target falls under one of the allowed roots, `False` otherwise.
  """

  # Domain(runtime.memory):
  # # Consolidating ephemeral sources once a fact is captured in memory
  # Once a fact has been written into a permanent memory note, the ephemeral material it was
  # distilled from — a run-log entry, or an older piece of memory state — may be deleted as
  # part of the same write. That deletion is confined to the memory subsystem's own two
  # trees, the run-log journal and the memory store itself; a consolidate target reaching
  # anywhere else in the repository is refused, so writing a note can never be used to delete
  # unrelated repository content.

  try:
    target_resolved = target.resolve()
  except (OSError, RuntimeError):
    return False

  # consolidate targets are constrained to the two repo-internal trees
  # waiver: filesystem path/filename idiom, not a domain constant
  safe_roots = [ (repo / ".logs").resolve(), (repo / ".memory").resolve() ]
  for root in safe_roots:
    try:
      target_resolved.relative_to(root)
      return True
    except ValueError:
      continue
  return False


# waiver: deliberate copy of constants.BOT_EMAIL_DOMAIN (sans "@") — skill-shipped script, no bin/ import path
_BOT_DOMAIN = "bot.invalid"
_MEMORY_PREFIX = "memory."
# The `git_author` field of an expert registration that holds its email address.
_EMAIL_KEY = "email"
# The per-path pathspec magic that makes git take one path as written. A git call that writes or can run
# a hook marks each path with it, because the global `--literal-pathspecs` option reaches the hooks' environment.
_LITERAL_MAGIC = ":(literal)"
# The longest note file, frontmatter included, in bytes.
_MAX_NOTE_BYTES = 1024
# The most notes one expert keeps.
_MAX_NOTES = 17
# A file name a note may be given.
_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# The name a title without a single usable letter collapses to, which tells nothing about the note.
_NO_SLUG = "untitled"
# The markdown suffix of a note.
_NOTE_SUFFIX = ".md"
# Quoted code, which may hold any language: a fenced block, then a span on one line.
_CODE_RE = re.compile(
  r"^[ ]*(`{3,}|~{3,})[^\n]*\n.*?^[ ]*\1[`~]*[ ]*$"
  r"|(`+)(?!`)[^\n]+?(?<!`)\2(?!`)", re.MULTILINE | re.DOTALL)
# How the Unicode names of the letters English prose may hold begin: accented Latin, and signs that count as letters.
_LATIN_NAMES = (
  "LATIN ", "MODIFIER LETTER ", "MICRO SIGN", "FEMININE ORDINAL ", "MASCULINE ORDINAL ", "INFORMATION SOURCE",
)


def _mark_literal(paths: list[str]) -> list[str]:
  """
  Mark each path so git takes it as written and never as a pattern.

  The marking is per path, so hooks that a git call runs inherit no literal-pathspec setting.

  Args:
    paths: Paths relative to the directory git runs in.

  Returns:
    The paths in the order given, each marked as a literal path.
  """
  return [ f"{_LITERAL_MAGIC}{path}" for path in paths ]


def _load_experts(repo: Path) -> dict:
  """
  Read the merged `lazy.settings.json[experts]` registry, the local overlay `lazy.settings.local.json` merged on.

  Args:
    repo: Absolute path to the repository worktree root.

  Returns:
    The registered experts by name, from both settings layers, or an empty dict when the settings are absent,
    unreadable (a layer that is not valid JSON or not a JSON object included), or declare no experts.
  """
  # the registry as the runtime dispatches from it: an expert registered only in the overlay is a registered expert
  try:
    # waiver: external settings section name and core settings scope, not internal keys
    experts = settings_cli.load_settings_section("experts", cwd = repo, scope = "merged")
  except (OSError, ValueError):
    # guard: an unreadable settings layer registers no expert
    return {}
  return experts if isinstance(experts, dict) else {}


def _get_git_author(experts: dict, expert: str) -> dict:
  """
  Take one expert's `git_author` out of the registry.

  Args:
    experts: The registered experts by name.
    expert: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    The expert's `git_author` dict, or an empty dict when the expert or its `git_author` is not declared.
  """
  entry = experts.get(expert)
  # waiver: external settings field name, not an internal key
  author = entry.get("git_author") if isinstance(entry, dict) else None
  return author if isinstance(author, dict) else {}


def _bare_email_local(email: str) -> str:
  """
  Strip the domain and every `memory.` layer from an email address.

  Args:
    email: An email address, possibly memory-prefixed.

  Returns:
    The local part with no `memory.` prefix left.
  """
  local = email.partition("@")[0]
  while local.startswith(_MEMORY_PREFIX):
    local = local[len(_MEMORY_PREFIX):]
  return local


def _is_other_expert_email(experts: dict, expert: str, email: str) -> bool:
  """
  Tell whether an email address belongs to a registered expert other than the given one.

  Args:
    experts: The registered experts by name.
    expert: The expert the memory write is for.
    email: The email address to attribute.

  Returns:
    True when the address, memory layers aside, is another registered expert's name or `git_author` email and not
    the given expert's own.
  """
  # the address to attribute and the expert's own address, each with its domain and memory layers stripped
  local = _bare_email_local(email)
  own = _bare_email_local(_get_git_author(experts, expert).get(_EMAIL_KEY) or f"{expert}@{_BOT_DOMAIN}")

  # the expert's own address names no other expert, whatever else is registered
  if local in (expert, own):
    return False

  # any other registered expert claiming the address by name or by its `git_author` email
  return any(
      local in (other, _bare_email_local(_get_git_author(experts, other).get(_EMAIL_KEY) or ""))
      for other, entry in experts.items() if other != expert and isinstance(entry, dict)
  )


def _resolve_memory_bot_identity(repo: Path, expert: str) -> tuple[str, str]:
  """
  Compute the `(name, email)` pair the worker uses to author memory commits.

  The identity follows the expert the worker was invoked for, never another expert whose session the worker
  happens to run in.

  Resolution order:
  1. `GIT_AUTHOR_NAME` / `GIT_AUTHOR_EMAIL` env vars (set by the
     expert pump when the worker is called inside a daemon-spawned expert), unless the env email, memory
     layers aside, names another registered expert than the invoked one, by expert name or by its
     `git_author` email. Such an email is skipped.
  2. `lazy.settings.json[experts][<expert>].git_author` derived identity of the invoked expert
     (covers operator-driven invocations like `/lazy-memory.reflect`, and the skipped env identity of 1).
  3. Hard fallback: bare expert name + `<expert>@<bot-domain>`.

  In all cases the `memory.` prefix is applied to both name and email
  local-part so commits land under `memory.<expert>` and downstream
  classifiers can identify them via the email-suffix rule (every email
  whose local-part is `[<prefix>.]*<known-expert>` belongs to that
  expert family).

  Args:
    repo: Absolute path to the repository worktree root.
    expert: Expert name as registered in `lazy.settings.json[experts]`.

  Returns:
    A two-tuple of `(name, email)` with the `memory.` prefix applied, ready
    for use as git commit author credentials.
  """

  # Domain(runtime.bot-identity):
  # # Memory-bot identity is the expert's own identity under a `memory.` layer
  # A memory-subsystem commit is authored by an identity derived from the expert whose
  # memory changed, never by the expert's own base identity — every name and every email's
  # local part carries a `memory.` prefix so the commit is unmistakably a memory-subsystem
  # write rather than the expert's ordinary work. The base identity is resolved once, then
  # the prefix is applied idempotently: if the base identity already carries the prefix (for
  # example when the caller runs inside an already memory-attributed process) it is stripped
  # first, so the layer is applied exactly once rather than compounding. Downstream tooling
  # that classifies commits by author recognizes any email whose local part matches the
  # expert's name preceded by zero or more `memory.` prefixes as belonging to that expert's
  # memory-writing activity.
  # The memory commit always follows the expert whose memory changed — the one the write was made
  # for — and never another expert whose session the write happens to run in. An identity inherited
  # from the surrounding session serves as the base only while it is that expert's own or belongs
  # to no other registered expert. An inherited identity that names another registered expert, by
  # its name or by its configured commit-author address, is set aside, and the base becomes the
  # expert's own registered identity, or the bare expert name under the bot domain when none is registered.

  env_name = os.environ.get("GIT_AUTHOR_NAME",  "").strip()
  env_email = os.environ.get("GIT_AUTHOR_EMAIL", "").strip()
  experts = _load_experts(repo)

  # an inherited identity is the base unless it names another registered expert, as it does for a child agent
  # writing its own memory inside another expert's session
  if env_name and env_email and not _is_other_expert_email(experts, expert, env_email):
    base_name, base_email = env_name, env_email
  else:
    fm = _get_git_author(experts, expert)
    # waiver: memory-note frontmatter key (canonical home is the note format), not a reusable cross-module key
    base_name  = fm.get("name")  or expert
    # waiver: memory-note frontmatter key (canonical home is the note format), not a reusable cross-module key
    base_email = fm.get("email") or f"{expert}@{_BOT_DOMAIN}"

  # strip any pre-existing memory.* prefix to avoid memory.memory.foo
  # when the env vars were already memory-prefixed (operator-driven path).
  bare_name  = base_name[len(_MEMORY_PREFIX):]  if base_name.startswith(_MEMORY_PREFIX)  else base_name
  bare_email_local, _, bare_email_domain = base_email.partition("@")
  if bare_email_local.startswith(_MEMORY_PREFIX):
    bare_email_local = bare_email_local[len(_MEMORY_PREFIX):]
  domain = bare_email_domain or _BOT_DOMAIN
  return (f"{_MEMORY_PREFIX}{bare_name}", f"{_MEMORY_PREFIX}{bare_email_local}@{domain}")


def _query_tracked_paths(repo: Path, paths: list[str]) -> set[str]:
  """
  Return the subset of `paths` that git tracks.

  Args:
    repo: Absolute path to the repository worktree root.
    paths: Repo-relative paths to look up.

  Returns:
    The repo-relative paths among `paths` that git tracks.

  Raises:
    WriteError: With a `commit-failed` message when git cannot list the tracked paths.
  """
  # the names are taken literally, and the NUL-separated listing spells each one as written, never
  # quoted, so it compares equal to the path it was asked about
  result = subprocess.run(
    ["git", "--literal-pathspecs", "ls-files", "-z", "--", *paths],
    cwd = repo, capture_output = True, check = False,
  )

  # guard: a failed listing answers nothing — it is never read as "git tracks none of these"
  if result.returncode != 0:
    raise WriteError(
      f"commit-failed: git ls-files returned {result.returncode}: "
      f"{result.stderr.decode('utf-8', 'replace').strip()}"
    )

  # the listing is captured as bytes and decoded here, so no byte of a name is rewritten on the way
  listing = result.stdout.decode(
    "utf-8",
    # waiver: stdlib decode-error mode, not a domain constant
    errors = "surrogateescape",
  )
  return { path for path in listing.split("\0") if path }


def _is_diff_empty(repo: Path, paths: list[str]) -> bool:
  """
  Return True when the worktree matches HEAD on every one of `paths`.

  Tell a true no-op write, such as a byte-identical overwrite or an idempotent re-run, from a real change.
  Only the given paths are compared, so unrelated changes elsewhere in the repository never count.

  Args:
    repo: Absolute path to the repository worktree root.
    paths: Repo-relative paths this write touched.

  Returns:
    True when none of `paths` differs from HEAD; False when at least one does.
  """
  result = subprocess.run(
    ["git", "--literal-pathspecs", "diff", "--quiet", "HEAD", "--", *paths],
    cwd = repo, capture_output = True, check = False,
  )
  return result.returncode == 0


def _atomic_commit_memory(repo: Path,
                          expert: str,
                          paths: list[Path],
                          title: str,
                          *,
                          identity: tuple[str, str] | None = None) -> str | None:
  """
  Commit the memory-touching paths under the memory-bot identity.

  The commit carries exactly the write's own paths, so content other writers parked in the shared index stays
  unpublished, and a byte-identical write makes no commit.

  Notes:
    - A path git does not yet track is registered in the index as an intent-to-add entry, which holds no content.
    - A path missing on disk is committed as a deletion only when git tracks it.
    - When the commit fails, the intent-to-add entries the call registered are withdrawn, so the index is left as
      it was before the call while the changes stay in the worktree.

  Args:
    repo: Absolute path to the repository worktree root.
    expert: Expert identifier used to resolve the memory-bot commit identity.
    paths: Candidate paths to commit; entries missing on disk count as deletions when git tracks them.
    title: Note title used to build the commit subject.
    identity: The `(name, email)` commit identity the caller already resolved; None resolves it from `expert`.

  Returns:
    The new commit SHA (7 hex chars) on success, or `None` when there was nothing to commit.

  Raises:
    WriteError: With a `commit-failed` message when looking up the tracked paths, registering new files or
      committing fails; a failed lookup refuses the commit.
  """
  # split the candidates into files on disk and files gone from it; a gone file only counts
  # when git tracks it (a consolidated drop), since a path git never knew has nothing to delete
  present_paths = [str(p.relative_to(repo)) for p in paths if p and p.exists()]
  gone_paths = [str(p.relative_to(repo)) for p in paths if p and not p.exists()]
  tracked = _query_tracked_paths(repo, [*present_paths, *gone_paths])
  removed_paths = [p for p in gone_paths if p in tracked]

  # guard: no file on disk and no tracked deletion leaves nothing to commit
  if not present_paths and not removed_paths:
    return None

  # Domain(runtime.git-safety):
  # # A memory write never uses the shared staging area
  # The repository's staging area is shared with the operator and with other writers, so a memory write
  # never places its content there. A file the write created is only announced to version control with an
  # intent-to-add registration, which carries no content. The commit names the write's own paths explicitly
  # and takes their content directly from the working tree, never from what happens to be staged. A path
  # removed from disk counts as a deletion only when version control already knows it. When the commit
  # fails, the write withdraws its own registrations, so the staging area is left exactly as it was before
  # the write, while the changes stay in the working tree. A write identical to the last committed content
  # produces no commit.

  # the write's own footprint — every git verb below is limited to it, because the index is
  # shared and whatever else sits there belongs to the operator or another routine
  own_paths = [*present_paths, *removed_paths]

  # a file this write created is registered with intent-to-add, which stages no content; the
  # commit's pathspec then carries every path straight from the worktree, so the operator's
  # index never holds this write's content, not even when the commit fails
  new_paths = [p for p in present_paths if p not in tracked]
  if new_paths:
    add = subprocess.run(
      [ "git", "add", "-N", "--", *_mark_literal(new_paths) ],
      cwd = repo, capture_output = True, check = False,
    )

    # guard: a failed registration aborts the commit before anything is published
    if add.returncode != 0:
      raise WriteError(
        f"commit-failed: git add -N returned {add.returncode}: {add.stderr.decode('utf-8', 'replace').strip()}"
      )

  # guard: a byte-identical write leaves nothing to commit
  if _is_diff_empty(repo, own_paths):
    return None

  # commit the write's own paths under the memory-bot identity, the caller's when it resolved one, straight from the
  # worktree; each path is marked literal on its own, so the hooks the commit runs inherit no literal-pathspec
  # setting
  name, email = identity or _resolve_memory_bot_identity(repo, expert)
  commit_cmd = [
    "git",
    "-c", f"user.name={name}",
    "-c", f"user.email={email}",
    "-c", "commit.gpgsign=false",
    "commit", "-q", "-m", f"{_MEMORY_PREFIX}{expert}: {title}", "--", *_mark_literal(own_paths),
  ]
  # git ranks inherited GIT_AUTHOR_* / GIT_COMMITTER_* above `-c user.*`, so the memory-bot identity is pinned in
  # the environment too — otherwise a daemon-spawned expert's own identity would author the commit unprefixed
  commit_env = {
    **os.environ,
    "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
    "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email,
  }
  commit = subprocess.run(commit_cmd, cwd = repo, env = commit_env, capture_output = True, check = False)

  # guard: `git commit` failure withdraws this write's intent-to-add entries, so the index is left as it
  # was before the write while the changes stay in the worktree; surface as WriteError
  if commit.returncode != 0:
    if new_paths:
      subprocess.run(
        [ "git", "reset", "-q", "--", *_mark_literal(new_paths) ],
        cwd = repo, capture_output = True, check = False,
      )
    raise WriteError(
      f"commit-failed: git commit returned {commit.returncode}: {commit.stderr.decode('utf-8', 'replace').strip()}"
    )

  # report the short SHA of the commit that just landed
  sha = subprocess.run(
    ["git", "log", "-1", "--format=%h"], cwd = repo, capture_output = True, check = False,
  )
  # waiver: stdlib idiom, not a domain constant
  return sha.stdout.decode("ascii").strip() if sha.returncode == 0 else None


def write_note(repo: Path, expert: str, body: str, slug_override: str | None, consolidate: list[str],
               *, drop: Sequence[str] = ()) -> tuple[Path | None, str, list[Path]]:
  """
  Persist a memory note for one expert, remove the notes it replaces, and refresh the tag indexes this touches.

  Guarantees:
    - Every check passes before anything is written or removed; a refused call changes no file.
    - The note limit never refuses a call that replaces an existing note, only removes notes, or leaves fewer
      notes than there were.
    - Every tag file for a topic of the note, of its previous version or of a removed note is regenerated.
    - Git state is never touched; committing the returned paths under the memory-bot identity is entirely the
      caller's responsibility.

  Notes:
    - A consolidate target that is missing is reported to stderr and does not abort the call.

  Args:
    repo: Absolute path to the repository root.
    expert: Expert identifier whose memory directory receives the note.
    body: Full note text including its opening YAML frontmatter block; blank text writes no note and is accepted
      only together with `drop`.
    slug_override: Explicit slug to use for the note filename; when `None` the slug is derived
      from the frontmatter title and deduplicated against existing notes.
    consolidate: Repo-relative or absolute paths to remove after the note is written. Each
      path must resolve under `.logs/` or `.memory/`.
    drop: Slugs of the expert's own notes to remove.

  Returns:
    A tuple of (note_path, title, touched_paths). `note_path` is None when the call only removed notes. `title` is
    the frontmatter title, or a line naming the removed notes, and serves as the commit subject. `touched_paths` is
    every path the caller must commit: the note, each regenerated tag file (local + global), and each removed file
    (a path that no longer exists on disk after this call is a deletion to commit).

  Raises:
    WriteError: If the call is refused (a consolidate path outside the allowed roots or naming a folder, an
      invalid frontmatter, an unusable slug, a note to remove that does not exist or is the one being written,
      prose that is not English, a note that is too long, a memory that is full), or if a file to remove cannot be
      deleted for a reason other than its absence.
    OSError: If the note or a tag file cannot be written.
  """
  repo = Path(repo)

  # Contract:
  # Every check MUST pass before any file is written or removed; a refused call changes nothing on disk.

  # Domain(runtime.memory):
  # # Limits of an expert's memory
  # A note is at most one kilobyte with its frontmatter, and an expert keeps at most seventeen notes, so the
  # whole memory stays small enough to be worth reading before every job. A note over the size is refused, and the
  # expert shortens it in the same run. A new note beyond the count is refused until the expert drops or
  # merges an old one, because only the expert can tell which note matters less. Rewriting a note in place and
  # removing notes are always possible, and so is any change that leaves fewer notes than there were. A memory from
  # before the limits can therefore always be brought under them.

  # refuse the whole op if any consolidate path would escape .logs/ or .memory/
  removed = [ Path(c) if Path(c).is_absolute() else repo / c for c in consolidate ]
  for given, path in zip(consolidate, removed, strict = True):
    # guard: refuse the whole op when any consolidate target escapes the safe roots
    if not _is_safe_consolidate_path(repo, path):
      raise WriteError(f"consolidate-out-of-scope: {given}")

    # guard: a folder cannot be removed as a file, and the attempt would fail only after the note is written
    if path.is_dir() and not path.is_symlink():
      raise WriteError(f"consolidate-not-a-file: {given}")

  # the notes the expert has now, against which the new note and the drops are judged
  # waiver: filesystem path/filename idiom, not a domain constant
  memory_root = repo / ".memory"
  expert_dir = memory_root / expert
  existing = { note.stem for note in _iter_notes(expert_dir) }

  # the notes to drop are the expert's own
  for slug in drop:
    # guard: only a note the expert has can be dropped, so no name leads out of its folder
    if slug not in existing:
      raise WriteError(f"drop-missing: {slug}: {expert} has no such note")
  dropped = [ expert_dir / f"{slug}{_NOTE_SUFFIX}" for slug in dict.fromkeys(drop) ]

  # a call without a body only removes notes; with one, the note passes every check here
  note_path, title, topics = None, f"drop {', '.join(dict.fromkeys(drop))}", set()
  text = body if body.endswith("\n") else body + "\n"
  if body.strip() or not drop:
    fields = _validate_text(text)
    title = str(fields[MemoryFrontmatterKey.TITLE])
    slug = _choose_slug(expert_dir, title, slug_override, existing)
    note_path = expert_dir / f"{slug}{_NOTE_SUFFIX}"
    gone = { path.resolve() for path in (*removed, *dropped) }

    # two names that differ only in case are one file on a case-insensitive disk
    is_removed = note_path.exists() and any(path.exists() and path.samefile(note_path) for path in gone)

    # guard: a call cannot both write and remove one note
    if is_removed or note_path.resolve() in gone:
      raise WriteError(f"drop-conflict: {slug}: the call writes this very note")
    kept = { name for name in existing if (expert_dir / f"{name}{_NOTE_SUFFIX}").resolve() not in gone }

    # Contract:
    # The note limit NEVER refuses a call that replaces an existing note, only removes notes, or leaves fewer notes
    # than there were, so a memory over the limit can always be brought under it.

    # guard: a new note needs a free place, unless the call leaves fewer notes than there were
    if slug not in existing and len(kept) + 1 > _MAX_NOTES and len(kept) + 1 >= len(existing):
      raise WriteError(
        f"memory-full: {expert} would hold {len(kept) + 1} notes, the limit is {_MAX_NOTES}. In this same run "
        "remove a note that matters less with --drop <slug>, or merge two notes into this one and drop both, then "
        f"write again. Notes now: {', '.join(sorted(kept))}")
    topics = _read_topics(note_path) | { topic_from_tag(tag) for tag in fields[MemoryFrontmatterKey.TAGS] }

  # Contract:
  # Every tag file for a topic of the note, of its previous version, or of a note this call removes MUST be
  # regenerated, so no index line outlives the note it names.

  # the topics of every note that goes, by the expert that owns it, are read while the note is still there
  touched = { expert: topics }
  for path in (*dropped, *removed):
    if (owner := _find_owner(memory_root, path)) is not None:
      touched.setdefault(owner, set()).update(_read_topics(path))

  # everything is checked: the note is written, then the removed files go
  if note_path is not None:
    expert_dir.mkdir(parents = True, exist_ok = True)
    note_path.write_text(text, encoding = "utf-8")
  for path in (*dropped, *removed):
    try:
      path.unlink()
    except FileNotFoundError:
      sys.stderr.write(f"consolidate-target-missing: {path}\n")
    except OSError as e:
      raise WriteError(f"consolidate-io-error: {path}: {e}") from e

  # Contract:
  # `write_note` NEVER touches git state; committing the returned paths under the
  # memory-bot identity is entirely the caller's responsibility.

  # the caller commits the note, every regenerated tag file and every removed file; a path that is gone is a deletion
  paths = [ *([ note_path ] if note_path is not None else []), *dropped, *removed ]
  for owner, names in touched.items():
    regen_touched_tags(memory_root, owner, sorted(names))
    paths.extend(
      holder / RepoDir.TAGS / f"{topic}{_NOTE_SUFFIX}"
      for topic in sorted(names) for holder in ( memory_root / owner, memory_root ))
  return ( note_path, title, list(dict.fromkeys(paths)) )


def _validate_text(text: str) -> dict:
  """
  Check the text of a note: its frontmatter, its language and its size.

  Args:
    text: The whole note as it would be written.

  Returns:
    The parsed frontmatter.

  Raises:
    WriteError: If the frontmatter is missing or invalid, the prose is not English, or the note is too long; the
      message names what is wrong.
  """
  fields, prose = _parse_body_frontmatter(text)
  try:
    validate_frontmatter(fields)
  except FrontmatterError as e:
    raise WriteError(f"frontmatter-invalid: {e}") from e

  # Domain(runtime.memory):
  # # Language of a memory note
  # Notes are written in English whatever language the work was in, so every expert can read every note. A letter
  # of another script in the title, the summary or the text therefore refuses the note. Words quoted as code are
  # exempt, because a note may have to name a foreign word exactly.

  # quoted code is not prose, so it may name a word of any language
  written = "\n".join([
    str(fields[MemoryFrontmatterKey.TITLE]), str(fields[MemoryFrontmatterKey.SUMMARY]), prose ])
  foreign = [ char for char in _CODE_RE.sub(" ", written) if _is_foreign_letter(char) ]

  # guard: the prose is not English
  if foreign:
    raise WriteError(
      f"note-not-english: the prose holds {foreign[0]!r}. Write title, summary and text in English and put a "
      "quoted foreign word in backticks, then write again in this same run")

  # guard: the note is an essay, not a rule
  if (size := len(text.encode())) > _MAX_NOTE_BYTES:
    raise WriteError(
      f"note-too-long: {size} bytes with frontmatter, the limit is {_MAX_NOTE_BYTES}. Shorten it to the rule and "
      "its reason, then write again in this same run")
  return fields


def _is_foreign_letter(char: str) -> bool:
  """
  Tell whether a character is a letter of a script other than Latin.

  Args:
    char: One character.

  Returns:
    True for a letter that English prose has no use for.
  """
  return char.isalpha() and not unicodedata.name(char, "").startswith(_LATIN_NAMES)


def _choose_slug(expert_dir: Path, title: str, given: str | None, existing: set[str]) -> str:
  """
  Choose the file name of a note.

  Args:
    expert_dir: The expert's memory folder.
    title: The note's title.
    given: The slug the caller asked for, or None to derive one from the title.
    existing: Slugs of the notes the expert has.

  Returns:
    The slug: the given one, or a free one made of the title.

  Raises:
    WriteError: If the given slug is neither a plain slug nor the name of an existing note, if the slug is the
      placeholder `untitled`, or if none was given and the title holds nothing a slug can be made of.
  """
  slug = given if given is not None else slugify(title)

  # guard: an old note keeps its name whatever it looks like, any other name must be a plain slug that says something
  if slug == _NO_SLUG or not (_SLUG_RE.fullmatch(slug) or slug in existing):
    raise WriteError(
      f"slug-missing: {slug!r} names no note. Give the note a name of its own with --slug <words-joined-by-dashes>, "
      "then write again in this same run")
  return slug if given is not None else resolve_slug(expert_dir, slug)


def _find_owner(memory_root: Path, path: Path) -> str | None:
  """
  Find the expert whose memory a file is a note of.

  Args:
    memory_root: Root of the expert-memory tree.
    path: The file.

  Returns:
    The expert's name, or None when the file is no note.
  """
  holder = path.resolve().parent
  is_note = holder.parent == memory_root.resolve() and not holder.name.startswith(".")
  return holder.name if is_note and path.suffix == _NOTE_SUFFIX else None


def _read_topics(note: Path) -> set[str]:
  """
  Read the topics a note on disk is indexed under.

  Args:
    note: The note file.

  Returns:
    Its topics, empty when the note does not exist or carries no readable tags.
  """
  tags = (_read_note_frontmatter(note) or {}).get(MemoryFrontmatterKey.TAGS) or []
  return {
    topic_from_tag(tag) for tag in ([ tags ] if isinstance(tags, str) else tags) if tag.startswith(TAG_PREFIX) }


def _main(argv: list[str]) -> int:
  """
  Run the lazy-memory.write worker from the command line, changing one expert's memory in a commit of its own.

  The note body comes from standard input. The commit is made under the memory-bot identity of the expert
  (`memory.<expert>` / `memory.<expert>@<bot-domain>`).

  Notes:
    - The commit identity is resolved before anything is written, so a failure to resolve it changes no file.
    - A success prints one line to stdout: the note path, or `-` when the call only removed notes, then a tab and
      the commit SHA, or `no-commit` when no commit was made.
    - A refusal or a failed commit prints its category to stderr; after a failed commit the changes stay in the
      worktree.

  Args:
    argv: Argument vector without the program name. Supports the positional `expert`, optional `--slug`,
      repeatable `--consolidate` and `--drop`, and `--repo`, a directory inside the repository (default:
      `$LAZY_REPO_ROOT`, then the working directory); the note lands at the root of the checkout that directory
      sits in, a linked worktree's own root inside one.

  Returns:
    `0` on success, with or without a commit; `2` when the change is refused or cannot be committed.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
    OSError: If the note or a tag file cannot be written.
  """
  # the command line names the expert, the slug, and what the call removes
  parser = argparse.ArgumentParser()
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("expert")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--slug", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--consolidate", action = "append", default = [])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--drop", action = "append", default = [])
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # body content arrives on stdin; the commit identity is resolved before anything is written, so a failure to
  # resolve it changes no file
  body = sys.stdin.read()
  repo = query_repo_root(args.repo)
  try:
    identity = _resolve_memory_bot_identity(repo, args.expert)
    note_path, title, touched_paths = write_note(
      repo, args.expert, body, args.slug, args.consolidate, drop = args.drop,
    )
  except WriteError as e:
    sys.stderr.write(f"{e}\n")
    return 2

  # commit what the write touched under the memory-bot identity, then report the note and the sha
  try:
    sha = _atomic_commit_memory(repo, args.expert, touched_paths, title, identity = identity)
  except WriteError as e:
    sys.stderr.write(f"{e}\n")
    return 2
  print(f"{note_path or '-'}\t{sha or 'no-commit'}")
  return 0


if __name__ == "__main__":
  raise SystemExit(_main(sys.argv[1:]))
