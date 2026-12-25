"""
Intake of requests that another repository left in the incoming folder, behind two verbs.

`accept-request` takes one complete delivery, a folder with its note and attachments, and makes it a request of the
catalog, or adds it to the request it supplements. The `lazy-spec.request-incoming` routine runs it once per delivery;
a non-zero exit makes the routine set the delivery aside and open an incident. `request-incoming` says where the
incoming folder is and prepares it.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import open_request  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import request_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_language  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import SpecKey, SpecValue  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_lockit import Lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from summary_render import apply_container_stats  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# The frontmatter keys a sender writes: the delivery's own id, and the id of the request it supplements.
_ID_KEY = "request_id"
_SUPPLEMENT_KEY = "request_supplement_to"

# The frontmatter prefixes of the keys only this catalog and its review write; a delivery never decides them.
_OWN_PREFIXES = ( "spec_", "review_" )

# The bot identity a delivery is committed under.
_AUTHOR_NAME = "lazy-spec.request-incoming"
_AUTHOR_EMAIL = f"{_AUTHOR_NAME}@bot.invalid"

# The lockit key of the line that links a request to the applied one it follows.
FOLLOWS_KEY = "request.follows"

_MD_SUFFIX = ".md"
_H1_PREFIX = "# "
_HIDDEN_PREFIX = "."
_GIT_DIR = ".git"
_GIT = "git"

# The core verb that keeps lines in the repository's `.gitignore`.
_CORE_IGNORE = "gitignore-ensure"

# waiver: the wire-shape keys of the `request-incoming` answer, read by the install and audit skills
_DIR_KEY = "dir"
_INBOX_DIR_KEY = "inbox_dir"
_EXISTS_KEY = "exists"
_IGNORED_KEY = "ignored"

# What became of a delivery, as the verb prints it.
_OPENED = "opened"
_ATTACHED = "attached"
_REPEATED = "repeated"
_WAITING = "waiting"

# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# Exit codes: a refused delivery, a command line that names nothing usable, and a worker stopped by SIGTERM.
_EXIT_REFUSED = 1
_EXIT_USAGE = 2
_EXIT_TERMINATED = 143


# ----------------------------------------------------------------------------------------
class DeliveryError(RuntimeError):
  """
  Refusal of one delivery; the message says why and is what the operator reads in the incident.
  """


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class _Delivery:
  """
  One folder waiting in the incoming folder.

  Attributes:
    folder: The delivered folder.
    text: The text of its note.
    request_id: The sender's id of this delivery.
    supplement_to: The id of the request it supplements; empty when it is a request of its own.
  """

  # The delivered folder
  folder: Path
  # The text of its note
  text: str
  # The sender's id of this delivery
  request_id: str
  # The id of the request it supplements, or an empty text
  supplement_to: str


# ----------------------------------------------------------------------------------------
class RequestIntake:
  """
  Intake of one catalog's incoming folder into its requests.
  """

  def __init__(self, settings_root: Path) -> None:
    """
    Create the intake of the catalog under a settings root.

    Args:
      settings_root: The directory holding `.claude/lazy.settings.json`.

    Raises:
      spec_paths.VaultRootError: When the settings name no usable requests folder or incoming folder.
    """
    # the folders every delivery is judged against
    self._settings_root = settings_root
    self._repo = flip_gate.repo_root(settings_root)
    self._requests = request_paths.requests_dir(settings_root)
    self._archive = request_paths.archive_dir(settings_root)
    self._incoming = request_paths.incoming_dir(settings_root)

  def accept(self, folder: Path) -> tuple[str, Path | None]:
    """
    Take one complete delivery into the catalog.

    Guarantees:
      - A new request, or the files a supplement adds, land in exactly one commit that carries nothing else but the
        requests folder's own recounted summary.
      - A delivery whose id a request or a supplement of the catalog already carries creates nothing.
      - No existing file of the catalog is overwritten, and a supplement never changes the note of its request.
      - A failure before the commit leaves the catalog and the delivery as they were.
      - The delivery is removed only after its content is committed.

    Args:
      folder: The delivered folder, directly in the incoming folder.

    Returns:
      What became of the delivery, and the note or folder it landed in, None when nothing landed.

    Raises:
      DeliveryError: When the delivery cannot be taken; the message says why.
      spec_paths.VaultRootError: When the settings name no usable folder.
      WorkerTerminated: When the worker was asked to stop.
      OSError: When a file cannot be read, written or removed.
      SystemExit: When the review of the new request cannot be opened.
      subprocess.CalledProcessError: When git fails.
    """

    # Domain(spec.requests):
    # # How a delivery becomes a request
    # A sender leaves a folder with a note of the folder's own name and whatever belongs to it, and marks the note
    # with an id of the sender's choosing. The folder becomes a request under its own name, or under the first free
    # variant of it when another request holds the name, and its review is opened at once. What only the catalog
    # decides, the state of the request and of its review, is never taken from the sender.
    # An id is accepted once. A delivery that carries an id already known to the catalog, applied requests included,
    # is a repeat: it is dropped, and nothing new appears.
    # A delivery may name the id of an earlier request and so supplement it. As long as that request has not been
    # applied, the delivered files join its attachments and its note stays as it is. When it has been applied, the
    # delivery becomes a new request that links to it. When it is itself still waiting to be accepted, the supplement
    # waits for it.

    # Contract:
    # A new request, or the files a supplement adds, land in exactly one commit that carries nothing else but the
    # requests folder's own recounted summary. The delivery is removed only after that commit.

    # Contract:
    # A delivery whose id a request or a supplement of the catalog already carries creates nothing.

    # Contract:
    # No existing file of the catalog is overwritten, and a supplement NEVER changes the note of its request.

    # Contract:
    # A failure before the commit leaves the catalog and the delivery as they were.

    delivery = self._read(folder)
    known = self._find_known_ids()

    # a repeat has landed before; only its leftover copy goes
    if (landed := known.get(delivery.request_id)) is not None:
      self._require_committed(landed, delivery.request_id)
      shutil.rmtree(folder)
      return _REPEATED, None

    # a supplement goes to its request, or waits for it, or follows it when it has been applied
    previous: Path | None = None
    if delivery.supplement_to:
      previous = known.get(delivery.supplement_to)

      # guard: the request named is not here yet
      if previous is None:
        self._require_awaited(delivery)
        return _WAITING, None
      if not self._is_applied(previous):
        target = self._attach(delivery, previous)
        shutil.rmtree(folder)
        return _ATTACHED, target

    # everything else is a request of its own
    note = self._open(delivery, previous)
    shutil.rmtree(folder)
    return _OPENED, note

  def _read(self, folder: Path) -> _Delivery:
    """
    Read a delivery and refuse one that cannot be taken whatever the catalog holds.

    Args:
      folder: The delivered folder.

    Returns:
      The delivery.

    Raises:
      DeliveryError: When it is no folder directly in the incoming folder, lacks its note or its id, names itself as
        the request it supplements, or holds a symlink or a git repository.
      OSError: When its files cannot be read.
    """
    # guard: a loose file carries no note and no attachments
    if folder.is_symlink() or not folder.is_dir():
      raise DeliveryError(f"{folder.name}: not a folder; a request is delivered as a folder with its note")

    # guard: only what lies directly in the incoming folder is a delivery, never a request or a stray path
    if folder.resolve().parent != self._incoming.resolve() or folder.name.startswith(_HIDDEN_PREFIX):
      raise DeliveryError(f"{folder}: not directly in the incoming folder {self._incoming}")

    # a link would carry foreign content into the catalog, and a repository inside it could not be committed
    for current, dirs, files in os.walk(folder):
      for name in ( *dirs, *files ):
        # guard: neither may enter the catalog
        if name == _GIT_DIR or ( Path(current) / name ).is_symlink():
          rel = ( Path(current) / name ).relative_to(folder).as_posix()
          raise DeliveryError(f"{folder.name}: holds {rel}, a link or a git repository, which cannot be taken")

    # guard: without the note of its own name nobody could tell what is asked
    note = folder / f"{folder.name}{_MD_SUFFIX}"
    if not note.is_file():
      raise DeliveryError(f"{folder.name}: no note {note.name} in the folder")

    # the note says whose delivery this is and what it supplements
    try:
      text = spec_paths.read_text(note)
    except UnicodeDecodeError as error:
      raise DeliveryError(f"{folder.name}: {note.name} is not UTF-8 text") from error
    values, _end = spec_frontmatter.parse(text)
    delivery = _Delivery(folder = folder, text = text, request_id = values.get(_ID_KEY, "").strip(),
                         supplement_to = values.get(_SUPPLEMENT_KEY, "").strip())

    # guard: without an id a repeated delivery could not be told from a new one
    if not delivery.request_id:
      raise DeliveryError(f"{folder.name}: {note.name} carries no {_ID_KEY} in its frontmatter")

    # guard: a delivery cannot supplement itself
    if delivery.supplement_to == delivery.request_id:
      raise DeliveryError(f"{folder.name}: {_SUPPLEMENT_KEY} names the delivery's own {_ID_KEY}")
    return delivery

  def _find_known_ids(self) -> dict[str, Path]:
    """
    Collect the sender ids the catalog's requests carry.

    Returns:
      Each id of a request, open or applied, and of a supplement that joined one, with the note of that request.

    Raises:
      OSError: When a folder of requests cannot be read.
      spec_paths.VaultRootError: When the settings name no usable folder.
    """
    known: dict[str, Path] = {}
    for shelf in ( self._archive, self._requests ):
      for request in request_paths.list_requests(shelf):
        # a supplement keeps the shape it was delivered in, a folder with a note of its own name
        notes = [ request ]
        if request.parent != shelf:
          notes += [ sub / f"{sub.name}{_MD_SUFFIX}" for sub in sorted(request.parent.iterdir()) if sub.is_dir() ]
        for note in notes:
          if found := _read_ids(note)[0]:
            known[found] = request
    return known

  def _require_committed(self, request: Path, request_id: str) -> None:
    """
    Require the request that carries an id to be committed, so dropping a repeat loses nothing.

    Args:
      request: The request's note.
      request_id: The id both carry.

    Raises:
      DeliveryError: When the request is on disk but in no commit.
    """
    rel = request.resolve().relative_to(self._repo.resolve()).as_posix()
    held = subprocess.run([ _GIT, "cat-file", "-e", f"HEAD:{rel}" ], cwd = str(self._repo), check = False,
                          capture_output = True)

    # guard: an uncommitted copy may still be thrown away, and the delivery would be the only one left
    if held.returncode != 0:
      raise DeliveryError(f"{rel} already carries {_ID_KEY} {request_id} but is not committed")

  def _require_awaited(self, delivery: _Delivery) -> None:
    """
    Require the request a supplement names to be waiting in the incoming folder itself.

    Args:
      delivery: The supplement.

    Raises:
      DeliveryError: When no request and no waiting delivery carries the id, or deliveries supplement each other in
        a circle.
      OSError: When the incoming folder cannot be read.
    """
    # every other delivery, finished or not, by its id
    waiting: dict[str, str] = {}
    for folder in self._incoming.iterdir():
      if folder.name != delivery.folder.name and folder.is_dir():
        request_id, supplement_to = _read_ids(folder / f"{folder.name}{_MD_SUFFIX}")
        if request_id:
          waiting[request_id] = supplement_to

    # guard: nobody here ever heard of the request
    if delivery.supplement_to not in waiting:
      raise DeliveryError(f"{delivery.folder.name}: {_SUPPLEMENT_KEY} names {delivery.supplement_to}, "
                          "which no request carries")

    # a chain of supplements that never reaches a request would wait forever
    seen = { delivery.request_id }
    link = delivery.supplement_to
    while link in waiting:
      # guard: a link met twice closes a circle
      if link in seen:
        raise DeliveryError(f"{delivery.folder.name}: {_SUPPLEMENT_KEY} leads back to the delivery itself")
      seen.add(link)
      link = waiting[link]

    # guard: the chain ends at the delivery it began with
    if link in seen:
      raise DeliveryError(f"{delivery.folder.name}: {_SUPPLEMENT_KEY} leads back to the delivery itself")

  def _is_applied(self, request: Path) -> bool:
    """
    Tell whether a request has been applied and so takes no more attachments.

    Args:
      request: The request's note.

    Returns:
      True for a request in the archive and for one whose status is no longer draft.
    """
    if request_paths.is_archived_request(request):
      return True
    values, _end = spec_frontmatter.parse(spec_paths.read_text(request))
    return values.get(SpecKey.STATUS, SpecValue.STATUS_DRAFT) != SpecValue.STATUS_DRAFT

  def _attach(self, delivery: _Delivery, request: Path) -> Path:
    """
    Land a supplement among the attachments of its request.

    Args:
      delivery: The supplement.
      request: The note of the request it supplements.

    Returns:
      The folder the files landed in.

    Raises:
      DeliveryError: When the request is a single file and has no folder for attachments, or a file cannot be
        committed.
    """
    # guard: the files around a single-file request belong to other requests
    if request.parent.resolve() == self._requests.resolve():
      raise DeliveryError(f"{delivery.folder.name}: the request {request.stem} is a single file and takes no "
                          "attachments; make it a folder first")

    # the supplement's own folder keeps its files apart from everything the request already holds
    target = self._pick_target(delivery, request.parent)
    self._land(delivery, target, subject = f"spec: attach {target.name} to request {request.stem}")
    return target

  def _open(self, delivery: _Delivery, previous: Path | None) -> Path:
    """
    Land a delivery as a new request and open its review.

    Args:
      delivery: The delivery.
      previous: The note of the applied request it follows, or None.

    Returns:
      The new request's note.

    Raises:
      DeliveryError: When a file cannot be committed.
    """
    target = self._pick_target(delivery, self._requests)
    note = target / f"{target.name}{_MD_SUFFIX}"

    # the note the catalog keeps: the sender's text without what only the catalog decides
    self._land(delivery, target, subject = f"spec: accept request {note.name}",
               note_text = self._compose_note(delivery.text, previous))
    return note

  def _pick_target(self, delivery: _Delivery, parent: Path) -> Path:
    """
    Choose the folder a delivery lands in.

    Args:
      delivery: The delivery.
      parent: The folder it lands under.

    Returns:
      A path that nothing holds yet, named after the delivery.
    """
    # the note is renamed with its folder, so a name another delivered file holds is not free either
    held = { entry.name for entry in parent.iterdir() } if parent.is_dir() else set()
    held |= { entry.stem for entry in delivery.folder.iterdir()
              if entry.suffix.lower() == _MD_SUFFIX and entry.stem != delivery.folder.name }
    return parent / request_paths.pick_free_name(parent, delivery.folder.name, frozenset(held))

  def _compose_note(self, text: str, previous: Path | None) -> str:
    """
    Turn a delivered note into the note of a request whose review is not opened yet.

    Args:
      text: The delivered note.
      previous: The note of the applied request it follows, or None.

    Returns:
      The note's text.
    """
    # the state of the request and of its review is the catalog's, whatever the sender wrote
    for key in spec_frontmatter.parse(text)[0]:
      if key in ( SpecKey.STATUS, SpecKey.CLASS ) or key.startswith(_OWN_PREFIXES):
        text = spec_frontmatter.drop_key(text, key)
    text = spec_frontmatter.set_scalar(text, SpecKey.STATUS, SpecValue.STATUS_DRAFT)

    # a request that follows no other needs no link
    if previous is None:
      return text

    # the link stands under the title, where the reader of the request meets it first
    target = previous.resolve().relative_to(self._settings_root.resolve()).with_suffix("").as_posix()
    line = Lockit.text(FOLLOWS_KEY, resolve_language.resolve_repo_language(self._settings_root)).format(
        wikilink = target)
    end = spec_frontmatter.parse(text)[1]
    lines = spec_frontmatter.split_lines(text[end:], keepends = True)
    fenced = spec_frontmatter.fenced_lines(lines)
    title = next(( at for at, content in enumerate(lines) if content.startswith(_H1_PREFIX) and not fenced[at] ), -1)
    head = "".join(lines[:title + 1])
    if head and not head.endswith("\n"):
      head += "\n"
    rest = "".join(lines[title + 1:]).lstrip("\n")
    return f"{text[:end]}{head}\n{line}\n\n{rest}"

  def _land(self, delivery: _Delivery, target: Path, *, subject: str, note_text: str | None = None) -> None:
    """
    Copy a delivery to its place and commit it, or leave no trace of it.

    Args:
      delivery: The delivery.
      target: The folder it lands in, which does not exist yet.
      subject: The commit subject.
      note_text: The text of a new request's note, whose review is then opened; None copies the note as delivered.

    Raises:
      DeliveryError: When git ignores a file of the delivery, or carries none of it.
      WorkerTerminated: When the worker was asked to stop.
      OSError: When a file cannot be read or written.
      SystemExit: When the review of the new request cannot be opened.
      subprocess.CalledProcessError: When git fails.
    """
    inbox = self._requests / request_paths.REQUESTS_NOTE
    inbox_before = inbox.read_bytes() if inbox.is_file() else None
    landed = False
    try:
      copied = self._copy(delivery, target)
      note = target / f"{target.name}{_MD_SUFFIX}"
      paths = [ target ]

      # a request gets its own note and an open review, and the summary of the requests counts it
      if note_text is not None:
        spec_paths.write_text_atomic(note, note_text)
        open_request.open_naked_file(note)
        if inbox_before is not None and apply_container_stats(inbox):
          paths.append(inbox)
      self._require_tracked(delivery, copied)

      # a termination asked for during the commit is raised only after it, so the outcome is known when it is
      with TerminationHold.hold():
        landed = flip_gate.commit_paths(self._repo, paths, subject = subject, author_name = _AUTHOR_NAME,
                                        author_email = _AUTHOR_EMAIL, repaint = False)

      # guard: without a commit the copy would be the only trace of the delivery, and an uncommitted one
      if not landed:
        raise DeliveryError(f"{delivery.folder.name}: nothing could be committed under {self._repo}")
    # waiver: the rollback boundary catches every exception on purpose, an interrupt included — a copy must never
    # outlive a commit that did not land, and the exception is re-raised unchanged
    except BaseException:
      if not landed:
        shutil.rmtree(target, ignore_errors = True)
        if inbox_before is not None and inbox.read_bytes() != inbox_before:
          inbox.write_bytes(inbox_before)
      raise

  @staticmethod
  def _copy(delivery: _Delivery, target: Path) -> list[Path]:
    """
    Copy the visible files of a delivery, its note renamed after the target.

    Args:
      delivery: The delivery.
      target: The folder to create.

    Returns:
      The copies.
    """
    copied: list[Path] = []
    target.mkdir(parents = True)
    for current, dirs, files in os.walk(delivery.folder):
      # the manifest and the droppings of tools are hidden, and none of them is part of the request
      dirs[:] = sorted(name for name in dirs if not name.startswith(_HIDDEN_PREFIX))
      place = target / Path(current).relative_to(delivery.folder)
      place.mkdir(exist_ok = True)
      for name in sorted(files):
        # guard: a hidden file is no part of the request
        if name.startswith(_HIDDEN_PREFIX):
          continue
        is_note = Path(current) == delivery.folder and name == f"{delivery.folder.name}{_MD_SUFFIX}"
        copied.append(place / ( f"{target.name}{_MD_SUFFIX}" if is_note else name ))
        shutil.copyfile(Path(current) / name, copied[-1])
    return copied

  def _require_tracked(self, delivery: _Delivery, copied: list[Path]) -> None:
    """
    Require git to carry every file of a delivery, so none is lost without a word.

    Args:
      delivery: The delivery.
      copied: The copies in the catalog.

    Raises:
      DeliveryError: When git ignores a file; the message names it.
    """
    # the names travel NUL-separated as bytes, so no spelling of a file name changes on the way
    root = self._repo.resolve()
    names = [ path.resolve().relative_to(root).as_posix() for path in copied ]
    done = subprocess.run([ _GIT, "check-ignore", "-z", "--stdin" ], cwd = str(self._repo), check = False,
                          input = b"\0".join(os.fsencode(name) for name in names), capture_output = True)
    if ignored := [ name for name in os.fsdecode(done.stdout).split("\0") if name ]:
      raise DeliveryError(f"{delivery.folder.name}: git ignores {', '.join(ignored)}, so it would be lost")


def _read_ids(note: Path) -> tuple[str, str]:
  """
  Read the sender's id of a note and the id it supplements.

  Args:
    note: The note, which need not exist.

  Returns:
    Both ids, each empty when the note does not carry it or cannot be read.
  """
  try:
    values, _end = spec_frontmatter.parse(spec_paths.read_text(note))
  # an unfinished or broken note carries no id yet; its own delivery is judged when it is complete
  except (OSError, UnicodeDecodeError):
    return "", ""
  return values.get(_ID_KEY, "").strip(), values.get(_SUPPLEMENT_KEY, "").strip()


def _find_ignore_entry(folder: Path, repo: Path) -> Path | None:
  """
  Find the path inside a repository that must be ignored for an incoming folder to stay out of git.

  Args:
    folder: The incoming folder as configured.
    repo: The repository root.

  Returns:
    The folder itself, or the symlink inside the repository it is reached through; None when it lies outside.
  """
  # the configured spelling comes first; a place reached from outside may still lie inside the repository
  lexical = Path(os.path.normpath(folder))
  for path, root in ( ( lexical, repo ), ( folder.resolve(), repo.resolve() ) ):
    if path != root and path.is_relative_to(root):
      # git sees a symlink as one file, whatever lies behind it
      steps = [ step for step in ( path, *path.parents ) if step != root and step.is_relative_to(root) ]
      return next(( step for step in reversed(steps) if step.is_symlink() ), path)
  return None


def _is_ignored(entry: Path, repo: Path) -> bool:
  """
  Tell whether git ignores a path of a repository.

  Args:
    entry: The path.
    repo: The repository root.

  Returns:
    True when an ignore rule covers it.

  Raises:
    RuntimeError: When git cannot judge the path.
  """
  done = subprocess.run([ _GIT, "check-ignore", "-q", "--", str(entry) ], cwd = str(repo), check = False,
                        capture_output = True, text = True, errors = _DECODE_ERRORS)

  # guard: 0 and 1 are the two answers, anything else is a failure
  if done.returncode not in ( 0, 1 ):
    raise RuntimeError(f"git cannot tell whether {entry} is ignored: {done.stderr.strip()}")
  return done.returncode == 0


def describe_incoming(settings_root: Path, *, ensure: bool = False) -> dict[str, str | bool | None]:
  """
  Say where a catalog's incoming folder is, and prepare it when asked.

  Guarantees:
    - Without `ensure` nothing is written.
    - With `ensure` the folder exists afterwards, and git ignores it when it lies inside the repository; a second run
      changes nothing.

  Args:
    settings_root: The directory holding `.claude/lazy.settings.json`.
    ensure: Whether to create the folder and keep it out of git.

  Returns:
    `dir`, the folder's absolute path; `inbox_dir`, the path a routine takes, relative to the repository root when
    the folder lies in it; `exists`; and `ignored`, whether git ignores the folder, None when it lies outside.

  Raises:
    spec_paths.VaultRootError: When the setting is refused.
    RuntimeError: When git cannot judge the folder, or the core CLI fails to keep it out of git.
    OSError: When the folder cannot be created.
  """

  # Contract:
  # Without `ensure` nothing is written. With it the folder exists afterwards and git ignores it when it lies inside
  # the repository; a second run changes nothing.

  folder = request_paths.incoming_dir(settings_root)
  repo = flip_gate.repo_root(settings_root)
  entry = _find_ignore_entry(folder, repo)

  # the folder comes first, for an ignore rule that names a directory matches only one that exists
  if ensure:
    folder.mkdir(parents = True, exist_ok = True)
    if entry is not None and not _is_ignored(entry, repo):
      _keep_ignored(entry, repo)
  lexical = Path(os.path.normpath(folder))
  return {
      _DIR_KEY: str(lexical),
      _INBOX_DIR_KEY: lexical.relative_to(repo).as_posix() if lexical.is_relative_to(repo) else str(lexical),
      _EXISTS_KEY: folder.is_dir(),
      _IGNORED_KEY: None if entry is None else _is_ignored(entry, repo),
  }


def _keep_ignored(entry: Path, repo: Path) -> None:
  """
  Add one path to the repository's `.gitignore` through the core CLI.

  Args:
    entry: The path to ignore.
    repo: The repository root.

  Raises:
    RuntimeError: When the core CLI cannot be resolved or refuses the line.
  """
  root = repo if entry.is_relative_to(repo) else repo.resolve()
  line = f"/{entry.relative_to(root).as_posix()}"
  done = subprocess.run([ sys.executable, str(spec_paths.resolve_core_cli(repo)), _CORE_IGNORE, line, "--cwd",
                          str(repo) ], cwd = str(repo), check = False, capture_output = True, text = True,
                        errors = _DECODE_ERRORS)

  # guard: a folder that git still sees would halt the runtime with its first delivery
  if done.returncode != 0:
    raise RuntimeError(f"{_CORE_IGNORE} {line} failed: {done.stderr.strip()}")


def main_accept(argv: list[str]) -> int:
  """
  Take one delivery into the catalog from the command line.

  Guarantees:
    - A delivery that waits for its request exits 0 and stays where it is.
    - A refused delivery exits 1 with the reason on stderr, and a worker asked to stop exits 143.

  Args:
    argv: Command-line arguments, excluding the program name: the delivered folder; `--cwd` names a directory inside
      the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process working directory).

  Returns:
    Exit code: 0 when the delivery was taken, repeated an earlier one or waits for its request; 1 when it was
    refused, with the reason on stderr; 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2 when an argument is unknown or malformed, and with the review's own failure code when
      the review of the new request cannot be opened.
    spec_paths.VaultRootError: When the settings name no usable folder.
  """

  # Contract:
  # A delivery that waits for its request exits 0 and stays where it is. A refused delivery exits 1 with the reason
  # on stderr, and a worker asked to stop exits 143. The routine sets a delivery aside on a non-zero exit.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs accept-request")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("folder", type = Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the runtime asks a worker that outlived its timeout to stop before it kills it; the handler turns that request
  # into an exception the intake rolls back on
  TerminationHold.install()
  try:
    outcome, place = RequestIntake(spec_locator.query_settings_root(args.cwd)).accept(args.folder.absolute())
  except WorkerTerminated as stop:
    sys.stderr.write(f"accept-request: {stop}; the delivery stays\n")
    return _EXIT_TERMINATED

  # a git failure says why only on its own stderr
  except subprocess.CalledProcessError as error:
    detail = error.stderr.decode(errors = _DECODE_ERRORS) if isinstance(error.stderr, bytes) else error.stderr
    sys.stderr.write(f"accept-request: {args.folder.name}: {error}: {( detail or '' ).strip()}\n")
    return _EXIT_REFUSED
  except (RuntimeError, OSError, ValueError) as error:
    sys.stderr.write(f"accept-request: {error}\n")
    return _EXIT_REFUSED
  print(f"accept-request: {args.folder.name} -> {outcome}{f' {place}' if place else ''}")
  return 0


def main_incoming(argv: list[str]) -> int:
  """
  Print where the incoming folder is as a JSON object, and prepare it with `--ensure`.

  Args:
    argv: Command-line arguments, excluding the program name; `--ensure` creates the folder and keeps it out of git,
      `--cwd` names a directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable,
      then the process working directory).

  Returns:
    Exit code: 0 when the answer is printed, 2 when the folder cannot be prepared or judged.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
    spec_paths.VaultRootError: When the settings name no usable folder.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs request-incoming")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--ensure", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # one object on stdout, or the reason on stderr
  try:
    answer = describe_incoming(spec_locator.query_settings_root(args.cwd), ensure = args.ensure)
  except (RuntimeError, OSError) as error:
    sys.stderr.write(f"request-incoming: {error}\n")
    return _EXIT_USAGE
  print(json.dumps(answer, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main_accept(sys.argv[1:]))
