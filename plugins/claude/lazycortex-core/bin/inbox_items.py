from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  IncidentKey, IncidentKind, IncidentPhase, IncidentSeverity, IncidentState,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import error_ledger  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# Name of the manifest a folder asset carries at its root
MANIFEST_NAME = ".folder-manifest.json"
# Name of the inbox subfolder items set aside are moved into
QUARANTINE_DIR = "_quarantine"
# Name of the quarantine subfolder failed items are moved into
ERRORS_DIR = "errors"
# Name of the quarantine subfolder items already in the domain data are moved into
DUPLICATES_DIR = "duplicates"
# Outcome token an expert reports for an item that is already in the domain data
DUPLICATE_OUTCOME = "duplicate"
# Seconds a duplicate stays in its quarantine subfolder before the routine deletes it: 30 days
DUPLICATE_RETENTION_SEC = 30 * 86400.0
# Protocol every folder job carries beside the routine's own
INBOX_PROTOCOL = "lazycortex-core:lazy-core.inbox-protocol"
# Consecutive spawn-level failures after which an item is quarantined
TRANSIENT_LIMIT = 5
# Seconds a folder may stay incomplete before it is reported
FOLDER_WAIT_SEC = 86400.0

# Repo-relative directory of the routine state file
_STATE_DIR_REL = ".runtime"
# File name pattern of one inbox routine's state file
_STATE_NAME = "lazy-core.inbox.{}.json"
# State-file key of the incomplete folders and their first sighting
_WAITING = "waiting"
# State-file key of the consecutive spawn-failure counters
_TRANSIENT = "transient"
# State-file key of the times the duplicates were set aside, by name in their subfolder
_DUPLICATES = "duplicates"
# Manifest key of the file list and the keys of one record
_FILES, _PATH, _SIZE, _SHA = "files", "path", "size", "sha256"
# Incident key patterns of a hung folder and a quarantined item
_FOLDER_INCIDENT = "inbox-folder:{}:{}"
_QUARANTINE_INCIDENT = "inbox-quarantine:{}:{}"
# Causes of the two incidents
_FOLDER_CAUSE = "inbox_folder_incomplete"
_QUARANTINE_CAUSE = "inbox_item_quarantined"
# Resolutions recorded when the incidents close
_FOLDER_RESOLUTION = "folder_settled"
_QUARANTINE_RESOLUTION = "quarantine_released"
# Separator of a fingerprint's fields and the tag that marks a folder's fingerprint
_FP_SEP, _FP_DIR = ":", "dir"
# Text encoding of the manifest and the state file
_UTF8 = "utf-8"
# Suffix of the temporary file a state write goes through before it replaces the original
_TMP_SUFFIX = ".tmp"
# Fixed not-ready reasons: no manifest, a manifest of the wrong shape, a manifest that lists itself
_NO_MANIFEST = "no manifest"
_BAD_SHAPE = "manifest is not an object with a files list"
_SELF_LISTED = "manifest lists itself"


# ----------------------------------------------------------------------------------------
class FolderManifest:
  """
  Readiness and identity of one folder asset in an inbox.

  Judges a folder by the manifest it carries and gives it an identity token, so callers act only on a complete
  folder and only on the instance they saw.
  """

  @staticmethod
  def query_unready(folder: Path) -> str | None:
    """
    Tell why a folder is not yet complete, by its manifest.

    Guarantees:
      - `None` is returned only for a folder that matches its manifest exactly: every listed file is present
        as a regular file with the listed size and content, no other regular file is there, and the tree
        holds no symlink.
      - Never raises for the state of the folder; a missing, unreadable or malformed manifest, and a file that
        vanishes or changes while the tree is read, yield a not-ready reason.

    Args:
      folder: The folder asset.

    Returns:
      A one-line reason when the folder is not ready, `None` when it is.
    """

    # Contract:
    # `None` is returned only for a folder that matches its manifest exactly: every listed file is present
    # as a regular file with the listed size and content, no other regular file is there, and the tree holds
    # no symlink. Every other state returns a reason, so a caller that acts on `None` never sees a
    # partial or tampered folder.

    # Contract:
    # This method NEVER raises for the state of the folder. A manifest or file that is missing,
    # unreadable, malformed, or that vanishes or changes while the tree is read gives a not-ready
    # reason, because the caller does not guard the call and a raise would fail the whole tick.

    # Domain(runtime.routines):
    # # Folder asset readiness by manifest
    # A folder dropped into an inbox arrives piece by piece, often through a sync tool, so its mere presence says
    # nothing about whether it is complete. The producer therefore finishes it by writing a manifest listing every
    # file the folder holds with its size and content digest. A folder is handed over only when it matches that
    # manifest exactly: every listed file is present with the listed size and content, nothing unlisted is
    # there, and no symbolic link is in the tree, since a link could lead outside the folder. A folder with no
    # manifest, a malformed one, or any mismatch is incomplete and simply waits where it is; the next tick
    # judges it afresh, so a late-arriving file completes it without anyone touching it.

    # the manifest the folder carries at its root
    manifest = folder / MANIFEST_NAME

    # guard: a folder without a regular manifest file has not been handed over yet
    if manifest.is_symlink() or not manifest.is_file():
      return _NO_MANIFEST
    try:
      data = json.loads(manifest.read_text(encoding = _UTF8))
    except (OSError, ValueError) as error:
      return f"manifest unreadable: {error}"

    # guard: the manifest is an object whose file list is a list
    if not isinstance(data, dict) or not isinstance(data.get(_FILES), list):
      return _BAD_SHAPE

    # the listed records, keyed by their relative path
    listed: dict[str, dict] = {}
    for index, entry in enumerate(data[_FILES]):
      reason = FolderManifest._validate_entry(entry, index)

      # guard: a malformed record leaves the folder's content undefined
      if reason is not None:
        return reason

      # guard: a path listed twice cannot be checked against one file
      if entry[_PATH] in listed:
        return f"path listed twice: {entry[_PATH]}"
      listed[entry[_PATH]] = entry

    # a file that vanishes or changes while the tree is read leaves the folder not ready for this tick
    try:
      return FolderManifest._query_tree_mismatch(folder, listed)
    except OSError as error:
      return f"folder changed while read: {error}"

  @staticmethod
  def _query_tree_mismatch(folder: Path, listed: dict[str, dict]) -> str | None:
    """
    Tell how a folder's tree differs from its manifest records.

    Args:
      folder: The folder asset.
      listed: The manifest's well-formed records, keyed by their relative path.

    Returns:
      A one-line reason when the tree does not match the records, `None` when it does.

    Raises:
      OSError: A file of the tree vanishes, changes or cannot be read while it is compared.
    """
    # every regular file of the tree, by relative path; a symlink or a special file ends the check
    present: set[str] = set()
    for root, dirs, files in os.walk(folder):
      for name in [ *dirs, *files ]:
        path = Path(root) / name
        rel = path.relative_to(folder).as_posix()

        # guard: a symlink could point outside the folder, so a tree holding one is never ready
        if path.is_symlink():
          return f"symlink in tree: {rel}"

        # guard: anything but a directory or a regular file is no part of a handed-over folder
        if name in files and not stat.S_ISREG(path.lstat().st_mode):
          return f"not a regular file: {rel}"
        if name in files:
          present.add(rel)
    present.discard(MANIFEST_NAME)

    # every listed file is there and nothing else is
    missing = sorted(set(listed) - present)
    extra = sorted(present - set(listed))

    # guard: a listed file not in the tree leaves the folder incomplete
    if missing:
      return f"missing file: {missing[0]}"

    # guard: a file the manifest does not list makes the folder's content other than declared
    if extra:
      return f"unlisted file: {extra[0]}"

    # sizes first, digests only once every size matches
    for rel, entry in sorted(listed.items()):
      if (folder / rel).lstat().st_size != entry[_SIZE]:
        return f"size differs: {rel}"
    for rel, entry in sorted(listed.items()):
      # waiver: stdlib file-mode literal, not a domain constant
      with (folder / rel).open("rb") as handle:
        digest = hashlib.file_digest(handle, _SHA).hexdigest()
      if digest != entry[_SHA].lower():
        return f"content differs: {rel}"
    return None

  @staticmethod
  def _validate_entry(entry: object, index: int) -> str | None:
    """
    Tell why one manifest record is malformed.

    Args:
      entry: The record as parsed.
      index: Its position in the file list.

    Returns:
      A one-line reason, or `None` for a well-formed record.
    """
    # guard: a record is an object with a text path, an integer size and a text digest
    if (not isinstance(entry, dict) or not isinstance(entry.get(_PATH), str)
        or not isinstance(entry.get(_SIZE), int) or isinstance(entry.get(_SIZE), bool)
        or not isinstance(entry.get(_SHA), str)):
      return f"malformed record {index}"
    parts = entry[_PATH].split("/")

    # guard: a path is relative, inside the folder, and never names the manifest itself
    if entry[_PATH].startswith("/") or any(part in ( "", ".", ".." ) for part in parts):
      return f"path outside the folder: {entry[_PATH]}"
    if entry[_PATH] == MANIFEST_NAME:
      return _SELF_LISTED
    return None

  @staticmethod
  def query_fingerprint(folder: Path) -> str | None:
    """
    Build the identity token of a folder asset as it stands right now.

    Guarantees:
      - The token of an unchanged folder is stable between calls, and differs once the manifest content
        changes or the folder is replaced by a different directory under the same name.

    Args:
      folder: The folder asset.

    Returns:
      An opaque token, or `None` when the folder or its manifest cannot be read.
    """

    # Contract:
    # The token of an unchanged folder is stable between calls, and differs once the manifest content
    # changes or the folder is replaced by a different directory under the same name. Callers compare
    # tokens to tell whether the folder they dispatched is still the one at that path.

    # read the folder's identity and its manifest content
    try:
      info = folder.lstat()

      # guard: only a real directory is a folder asset
      if not stat.S_ISDIR(info.st_mode):
        return None
      digest = hashlib.sha256((folder / MANIFEST_NAME).read_bytes()).hexdigest()
    except OSError:
      return None
    return _FP_SEP.join(( _FP_DIR, str(info.st_dev), str(info.st_ino), digest ))


# ----------------------------------------------------------------------------------------
class InboxBook:
  """
  Per-routine bookkeeping of an inbox that survives between ticks.

  Remembers what the routine is waiting on, has given up on or has set aside as already done, and keeps the
  operator-facing error incidents for those items in step with the inbox.

  Responsibilities:
    - Persist its state to the routine's state file when `save` is called.
    - Move failed items into the errors subfolder of the inbox's quarantine and open an error incident for each,
      and close the incident again once the item leaves that subfolder.
    - Move items already in the domain data into the duplicates subfolder of the quarantine without any incident,
      and delete them once their retention has passed.
    - Move entries of the old quarantine layout, lying directly in the quarantine, into the errors subfolder.
    - Open error incidents for folders that stay incomplete, and close them again.

  Attributes:
    repo: Repository root that holds the runtime state and the error ledger.
    routine: Name of the inbox routine.
    inbox_dir: The routine's inbox directory.
    path: The routine's state file.
    waiting: First-sighting time, in Unix seconds, of each incomplete folder, by path.
    transient: Consecutive spawn-failure count of each item, by path.
    duplicates: Time, in Unix seconds, each duplicate was set aside, by its name in the duplicates subfolder.
  """

  def __init__(self, *, repo: Path, routine: str, inbox_dir: Path) -> None:
    """
    Load the routine's bookkeeping.

    Args:
      repo: Repository root that holds the runtime state and the error ledger.
      routine: Routine name.
      inbox_dir: The routine's inbox directory.
    """
    # where the routine's state and incidents live
    self.repo: Path = repo
    self.routine: str = routine
    self.inbox_dir: Path = inbox_dir
    self.path: Path = repo / _STATE_DIR_REL / _STATE_NAME.format(routine)

    # the state as loaded, and the working copy saved back when it changed
    self._loaded: dict[str, dict] = self._read_state()
    self.waiting: dict[str, float] = dict(self._loaded[_WAITING])
    self.transient: dict[str, int] = dict(self._loaded[_TRANSIENT])
    self.duplicates: dict[str, float] = dict(self._loaded[_DUPLICATES])

    # the open incidents of this routine, read once on first need
    # opt: assumes nothing but this book opens or closes the routine's inbox incidents during one tick; the
    # book adds and drops the keys it writes itself, so the memo stays exact for the tick it lives in
    self._open: set[str] | None = None

  def _read_state(self) -> dict[str, dict]:
    """
    Read the state file.

    A section of an unexpected shape, and any entry of the wrong type inside a section, is dropped.

    Returns:
      The state, empty in every section when the file is absent or unreadable.
    """
    try:
      data = json.loads(self.path.read_text(encoding = _UTF8))
    except (OSError, ValueError):
      data = {}

    # guard: anything but an object of mappings reads as an empty state
    if not isinstance(data, dict):
      data = {}
    waiting = data.get(_WAITING)
    transient = data.get(_TRANSIENT)
    duplicates = data.get(_DUPLICATES)
    return {
      _WAITING: { key: float(value) for key, value in waiting.items() if isinstance(value, (int, float)) }
                if isinstance(waiting, dict) else {},
      _TRANSIENT: { key: value for key, value in transient.items() if isinstance(value, int) }
                  if isinstance(transient, dict) else {},
      _DUPLICATES: { key: float(value) for key, value in duplicates.items()
                     if isinstance(value, (int, float)) and not isinstance(value, bool) }
                   if isinstance(duplicates, dict) else {},
    }

  def save(self) -> str | None:
    """
    Write the state file back when the waiting, spawn-failure and duplicate records changed.

    Guarantees:
      - Never raises; a failed write is returned as a reason for the caller to report.

    Returns:
      Why the write failed, or `None` when the state was written or did not change.
    """

    # Contract:
    # Saving NEVER raises: a failed write comes back as a reason, so the caller reports it in its own
    # result instead of losing the bookkeeping silently or crashing on it.

    # guard: an unchanged state is not rewritten
    state = { _WAITING: self.waiting, _TRANSIENT: self.transient, _DUPLICATES: self.duplicates }
    if state == self._loaded:
      return None
    try:
      self.path.parent.mkdir(parents = True, exist_ok = True)
      tmp = self.path.with_name(self.path.name + _TMP_SUFFIX)
      tmp.write_text(json.dumps(state, indent = 2), encoding = _UTF8)
      tmp.replace(self.path)
    except OSError as error:
      return f"inbox state write failed: {error}"
    return None

  def forget_departed(self) -> None:
    """
    Drop the spawn-failure counters of items no longer in the inbox.
    """
    # an item that left the inbox takes its count with it, so a later item under its name starts from scratch
    for key in [ key for key in self.transient if not Path(key).exists() and not Path(key).is_symlink() ]:
      del self.transient[key]

  def add_transient_failure(self, item: Path) -> int:
    """
    Count one more spawn-level failure of an item.

    Args:
      item: The inbox item.

    Returns:
      The item's consecutive spawn-failure count, this one included.
    """
    count = self.transient.get(str(item), 0) + 1
    self.transient[str(item)] = count
    return count

  def reset(self, item: Path) -> None:
    """
    Drop an item's spawn-failure counter.

    Args:
      item: The inbox item.
    """
    self.transient.pop(str(item), None)

  def quarantine(self, item: Path, *, attempts: int, reason: str) -> bool:
    """
    Move a failed item into the errors subfolder of the quarantine and report it.

    Guarantees:
      - An item already held in the errors subfolder is never overwritten or replaced; the new item is kept under
        a distinct name beside it.
      - Never raises; returns `False` when the item is already gone or cannot be moved.

    Notes:
      - Drops the item's spawn-failure counter only when the item is moved or is already gone; a failed move
        keeps the item and its counter, so a later tick retries the move.
      - Under a name already taken in the errors subfolder, the item gets a `-2`, `-3`, … suffix.
      - Opens an `info` incident in the error ledger named after the quarantined item; `settle` closes it once
        the name leaves the errors subfolder.
      - The routine never deletes a quarantined item; it waits there for the operator.

    Args:
      item: The inbox item.
      attempts: How many times the item was tried.
      reason: Why the last attempt failed.

    Returns:
      `True` when the item was moved, `False` when it is gone or could not be moved.
    """

    # Contract:
    # An item already held in the errors subfolder is never overwritten or replaced; the new item is kept
    # under a distinct name beside it.

    # Contract:
    # Quarantining never raises: it returns `False` when the item is already gone or cannot be moved, and
    # a caller treats that as a failed item, not as a crash.

    # Domain(runtime.routines):
    # # Inbox quarantine
    # An item that failed for good is moved aside, whole, into the errors folder of the quarantine inside its own
    # inbox, so it stops being picked up while the operator still finds it next to where it came from. The
    # errors folder only ever accumulates evidence: an item whose name is already taken there is never
    # overwritten, it is kept beside the earlier one under the same name with a numbered suffix, counting up
    # from two. Moving the item is also what reports it: the operator is told once, with the item's name, how
    # many attempts were made and why the last one failed. A quarantined item no longer counts toward the retry
    # limit, and the routine never deletes it: it waits there for the operator's decision.

    # guard: an item already gone has nothing to quarantine, and its counter goes with it
    if not item.exists() and not item.is_symlink():
      self.reset(item)
      return False
    target = _move_aside(item, self.inbox_dir / QUARANTINE_DIR / ERRORS_DIR)

    # guard: the item stays where it is with its counter, so the next tick tries the move again
    if target is None:
      return False

    # a quarantined item no longer counts toward the spawn-failure limit, and the operator learns of it
    self.reset(item)
    incident = _QUARANTINE_INCIDENT.format(self.routine, target.name)
    error_ledger.record(self.repo, {
      IncidentKey.INCIDENT: incident,
      IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.ROUTINE_ERROR, IncidentKey.CAUSE: _QUARANTINE_CAUSE,
      IncidentKey.SEVERITY: IncidentSeverity.INFO, IncidentKey.ROUTINE: self.routine,
      IncidentKey.DETAIL: " ".join(f"{target.name}: quarantined after {attempts} attempt(s): {reason}".split()),
    })
    self._read_open().add(incident)
    return True

  def set_aside_duplicate(self, item: Path) -> bool:
    """
    Move an item that is already in the domain data into the duplicates subfolder of the quarantine.

    Guarantees:
      - An item already held there is never overwritten or replaced; the new item is kept under a distinct name
        beside it.
      - Never raises and never reports to the error ledger; returns `False` when the item is already gone or
        cannot be moved.

    Notes:
      - Under a name already taken in the duplicates subfolder, the item gets a `-2`, `-3`, … suffix.
      - Records when the item was set aside, so `purge_duplicates` deletes it once its retention has passed.
      - Drops the item's spawn-failure counter when the item is moved or is already gone; a failed move keeps
        the item and its counter, so a later tick retries the move.
      - Opens no error incident and the item does not count as a failure.

    Args:
      item: The inbox item.

    Returns:
      `True` when the item was moved, `False` when it is gone or could not be moved.
    """

    # Contract:
    # An item already held in the duplicates subfolder is never overwritten or replaced; the new item is
    # kept under a distinct name beside it.

    # Contract:
    # Setting a duplicate aside never raises and never writes to the error ledger: a duplicate is not a
    # failure, and a caller treats a `False` from a failed move as an item to retry, not as a crash.

    # Domain(runtime.routines):
    # # Inbox duplicates
    # An item the expert reports as already present in the domain data has nothing left to import, yet it is not
    # a failure either. It is neither drained nor retried: it is moved aside, whole, into the duplicates folder
    # of the quarantine, apart from the errors folder that holds the failed items, so the operator never
    # mistakes it for something that needs a decision. Nobody is told of it, and it does not count toward the
    # retry limit. A name already taken there gets a numbered suffix, counting up from two, as in the errors
    # folder. A duplicate is kept only for a limited time, after which the routine deletes it.

    # guard: an item already gone has nothing to set aside, and its counter goes with it
    if not item.exists() and not item.is_symlink():
      self.reset(item)
      return False
    target = _move_aside(item, self.inbox_dir / QUARANTINE_DIR / DUPLICATES_DIR)

    # guard: the item stays where it is with its counter, so the next tick tries the move again
    if target is None:
      return False

    # the duplicate is done with, and its retention starts now
    self.reset(item)
    self.duplicates[target.name] = time.time()
    return True

  def relocate_legacy(self) -> None:
    """
    Move every entry lying directly in the quarantine folder into its errors subfolder.

    Guarantees:
      - An entry lying directly in the quarantine folder is never deleted; it is moved into the errors subfolder
        under its own name whenever that name is free there, so an incident already open about it stays open.

    Notes:
      - Dot-named entries and the two outcome subfolders stay where they are.
      - An entry that cannot be moved stays in place and is tried again on the next tick.
      - The entry keeps its name, so an open incident about it stays open; a taken name gets a `-2`, `-3`, … suffix.
    """

    # Contract:
    # An entry lying directly in the quarantine folder is never deleted: it is moved into the errors
    # subfolder under its own name whenever that name is free there, so an incident already open about it
    # stays open.

    # Domain(runtime.routines):
    # # Quarantine before the outcome subfolders
    # The quarantine used to hold failed items directly, before it was split into an errors folder and a
    # duplicates folder. Such an item is a failure by nature, so on every tick the routine moves any entry lying
    # directly in the quarantine into the errors folder, under its own name when that is free. The report about
    # the item stays as it was, because it is tied to the name and the name does not change. An entry that
    # cannot be moved waits where it is and is tried again on the next tick.

    quarantine_dir = self.inbox_dir / QUARANTINE_DIR

    # guard: an inbox without a quarantine folder holds nothing to relocate
    if not quarantine_dir.is_dir() or quarantine_dir.is_symlink():
      return
    try:
      entries = sorted(quarantine_dir.iterdir())
    except OSError:
      # an unreadable folder is read again on the next tick
      return

    # every visible entry but the outcome subfolders is a failed item of the old layout
    for entry in entries:
      if entry.name.startswith(".") or (entry.name in ( ERRORS_DIR, DUPLICATES_DIR ) and entry.is_dir()
                                        and not entry.is_symlink()):
        continue
      _move_aside(entry, quarantine_dir / ERRORS_DIR)

  def purge_duplicates(self) -> None:
    """
    Delete the duplicates whose retention has passed.

    A duplicate is kept for 30 days after it was set aside.

    Guarantees:
      - Nothing outside the duplicates subfolder of the quarantine is ever deleted.
      - A failed item in the errors subfolder is never deleted, however old it is.

    Notes:
      - Updates the `duplicates` record; `save` persists it.
      - An entry found there without a recorded time is timed from this tick.
      - The record of an entry that is gone is dropped.
      - An entry that cannot be deleted stays, with its record, and is tried again on the next tick.
    """

    # Contract:
    # Purging deletes only entries of the duplicates subfolder of the quarantine; a failed item is never deleted
    # by the routine, however old it is.

    # Domain(runtime.routines):
    # # Duplicate retention
    # A duplicate is kept for 30 days after it was set aside, so the operator can still look at it, and is then
    # deleted by the routine on a later tick. A failed item is never deleted this way, however old: it waits in
    # the errors folder for the operator's decision. An entry the routine finds among the duplicates without
    # knowing when it came, for instance one the operator put there by hand, is timed from that moment. An entry
    # that cannot be deleted stays and is tried again.

    duplicates_dir = self.inbox_dir / QUARANTINE_DIR / DUPLICATES_DIR
    try:
      names = { entry.name for entry in duplicates_dir.iterdir() if not entry.name.startswith(".") }
    except OSError:
      # no folder, or an unreadable one: nothing is held there this tick
      names = set()

    # records of entries that are gone are dropped, new entries are timed from now
    now = time.time()
    self.duplicates = { name: moved for name, moved in self.duplicates.items() if name in names }
    for name in sorted(names - set(self.duplicates)):
      self.duplicates[name] = now

    # an entry past its retention is deleted whole, its record with it
    for name, moved in sorted(self.duplicates.items()):
      if now - moved >= DUPLICATE_RETENTION_SEC and _remove_entry(duplicates_dir / name):
        del self.duplicates[name]

  def note_unready(self, folder: Path, reason: str) -> None:
    """
    Record an incomplete folder, and report it once it has waited too long.

    Notes:
      - Opens at most one warn incident per folder, after the folder has stayed incomplete for a day.

    Args:
      folder: The incomplete folder.
      reason: Why it is not ready.
    """

    # Domain(runtime.routines):
    # # Incomplete folder report
    # An incomplete folder is normal for a while: the producer may still be copying it. Only one that stays
    # incomplete for a full day is a problem, since a day is far longer than any honest copy, and it is then
    # reported once, as a warning, with the reason it is not ready. The day is counted from the first tick
    # that saw the folder incomplete and is not restarted by later ticks. The report closes by itself when the
    # folder becomes complete or disappears, so a finished or withdrawn folder leaves no open warning behind.

    now = time.time()
    first = self.waiting.setdefault(str(folder), now)
    incident = _FOLDER_INCIDENT.format(self.routine, folder.name)

    # a folder still inside its window, or already reported, writes nothing; one past it is reported once
    if now - first < FOLDER_WAIT_SEC or incident in self._read_open():
      return
    error_ledger.record(self.repo, {
      IncidentKey.INCIDENT: incident, IncidentKey.PHASE: IncidentPhase.OPENED,
      IncidentKey.KIND: IncidentKind.ROUTINE_ERROR, IncidentKey.CAUSE: _FOLDER_CAUSE,
      IncidentKey.SEVERITY: IncidentSeverity.WARN, IncidentKey.ROUTINE: self.routine,
      IncidentKey.DETAIL: " ".join(f"{folder.name}: {reason}".split()),
    })
    self._read_open().add(incident)

  def settle(self, unready: set[str]) -> None:
    """
    Close the incidents of folders and quarantined items that no longer hold.

    Notes:
      - Closes the incident of a folder that became ready or disappeared, and of a quarantined item that left
        the errors subfolder of the quarantine.
      - Duplicates never have an incident, so their presence or removal changes nothing.

    Args:
      unready: The folders found incomplete on this tick, by path.
    """

    # Domain(runtime.routines):
    # # Quarantine incident closing
    # A quarantined item stays reported as long as its name is in the errors folder of the quarantine. Once the
    # name is gone from there, because the operator deleted it or moved it back into the inbox to be processed
    # again, the operator has dealt with it and the report closes by itself. Nobody has to acknowledge a
    # quarantined item separately. Only the errors folder counts: a duplicate is never reported, so its
    # presence or removal opens and closes nothing.

    # a folder that became ready or went away stops waiting, and its incident closes
    for key in sorted(set(self.waiting) - unready):
      del self.waiting[key]
      self._resolve(_FOLDER_INCIDENT.format(self.routine, Path(key).name), _FOLDER_RESOLUTION)

    # a quarantined item the operator removed or moved back closes its incident; an item of the old layout
    # still waiting in the quarantine root for its move into the errors folder is still held
    prefix = _QUARANTINE_INCIDENT.format(self.routine, "")
    quarantine_dir = self.inbox_dir / QUARANTINE_DIR
    for incident in sorted(self._read_open()):
      if incident.startswith(prefix):
        name = incident[len(prefix):]
        held = [ quarantine_dir / ERRORS_DIR / name, quarantine_dir / name ]
        if not any(path.exists() or path.is_symlink() for path in held):
          self._resolve(incident, _QUARANTINE_RESOLUTION)

  def _resolve(self, incident: str, resolution: str) -> None:
    """
    Close one incident when it is open.

    Args:
      incident: Incident key.
      resolution: Resolution recorded on the closing event.
    """
    # guard: an incident that is not open writes nothing
    if incident not in self._read_open():
      return
    error_ledger.resolve(self.repo, incident, resolution = resolution)
    self._read_open().discard(incident)

  def _read_open(self) -> set[str]:
    """
    Read the keys of this routine's open incidents.

    Returns:
      The keys of the routine's open incidents; empty when the ledger cannot be read.
    """
    # the ledger is read on the first need of the tick, the memo answers every later one
    if self._open is not None:
      return self._open
    prefixes = ( _FOLDER_INCIDENT.format(self.routine, ""), _QUARANTINE_INCIDENT.format(self.routine, "") )
    try:
      rows = error_ledger.read_incidents(self.repo, state = IncidentState.OPEN)
    except (OSError, ValueError):
      # reporting never breaks the work: an unreadable ledger opens and closes nothing this tick
      rows = []
    self._open = { str(row.get(IncidentKey.INCIDENT)) for row in rows
                   if str(row.get(IncidentKey.INCIDENT, "")).startswith(prefixes) }
    return self._open


def _move_aside(item: Path, folder: Path) -> Path | None:
  """
  Move an inbox item into a quarantine subfolder under the first free name.

  An entry already in the subfolder is never overwritten; a taken name gets a numbered suffix counting up from
  two.

  Args:
    item: The item to move.
    folder: The subfolder it goes into, created when absent.

  Returns:
    The item's new path, or `None` when it could not be moved.
  """
  # the first free name under the folder: the item's own, then `-2`, `-3`, …
  target = folder / item.name
  suffix = 2
  while target.exists() or target.is_symlink():
    target = folder / f"{item.name}-{suffix}"
    suffix += 1
  try:
    folder.mkdir(parents = True, exist_ok = True)
    shutil.move(str(item), str(target))
  except OSError:
    return None
  return target


def _remove_entry(entry: Path) -> bool:
  """
  Delete a file or a folder whole.

  A folder goes with its content, a symlink is unlinked and never followed, and an entry already absent counts
  as deleted.

  Args:
    entry: The entry to delete.

  Returns:
    `True` when the entry is gone, `False` when it could not be deleted.
  """
  try:
    # a real folder goes whole, anything else is unlinked
    if entry.is_dir() and not entry.is_symlink():
      shutil.rmtree(entry)
    else:
      entry.unlink(missing_ok = True)
  except OSError:
    return False
  return True
