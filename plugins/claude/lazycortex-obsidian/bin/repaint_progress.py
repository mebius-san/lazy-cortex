"""
The memory of a commit-triggered repaint that did not finish: which notes it settled and which it was writing.

One small file per triggering commit and vault under the repository's `.runtime/lazy-obsidian/repaint/` directory. It
stays while a run is under way, was cut off or ended with trouble; a run that left nothing to do removes its own. Every
read and write is best-effort: a memory that cannot be kept costs repeated work, never the repaint.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


class _Field:
  """
  Keys of a progress file.

  Attributes:
    VAULT: The vault the noted paths are relative to.
    RULES: The digest of the icon rules the settled notes were painted by.
    DONE: The notes already settled.
    WRITING: The notes being written when the file was saved.
  """

  # The vault the noted paths are relative to
  VAULT = "vault"
  # The digest of the icon rules the settled notes were painted by
  RULES = "rules"
  # The notes already settled
  DONE = "done"
  # The notes being written when the file was saved
  WRITING = "writing"


# Repo-relative directory of the progress files
_PROGRESS_REL = Path(".runtime") / "lazy-obsidian" / "repaint"
# The suffix of a progress file, and of the sibling it is written through
_SUFFIX, _TMP_SUFFIX = ".json", ".tmp"
# Seconds after which the file of a run nobody finished is dropped: thirty days, long past any retry of its commit
_STALE_AFTER_SEC = 30 * 24 * 60 * 60


# ----------------------------------------------------------------------------------------
class RepaintProgress:
  """
  What earlier runs for one commit already did, and what this run is doing.

  Responsibilities:
    - Records on disk the notes settled for the commit and the notes being written.

  Guarantees:
    - A progress file that cannot be read, written or removed never raises.

  Notes:
    - A progress file that cannot be read, written or removed raises nothing.
  """

  # Contract:
  # A progress file that cannot be read, written or removed NEVER raises to the caller: a memory that cannot be kept
  # costs repeated work, never the repaint.

  def __init__(self, repo: Path, vault: Path, sha: str, rules: str):
    """
    Read what an earlier run for the same commit left behind.

    Args:
      repo: The root of the checkout the vault sits in.
      vault: Resolved vault root.
      sha: The commit the repaint is scoped to.
      rules: The digest of the icon rules in force; notes settled by other rules count as not settled.
    """
    self._folder = repo / _PROGRESS_REL
    self._vault = str(vault)
    self._rules = rules
    # the vault is a part of the name, so two vaults of one repository never share a file
    vault_mark = hashlib.sha256(os.fsencode(self._vault)).hexdigest()[:12]
    self._file = self._folder / f"{hashlib.sha256(sha.encode()).hexdigest()[:40]}-{vault_mark}{_SUFFIX}"
    stored = self._read(self._file)

    # a write an earlier run was cut off in stays unfinished until some run handles the note
    self._writing: list[str] = stored.get(_Field.WRITING, [])

    # notes settled under other rules may look different now, so they are handled again
    self._done: set[str] = set(stored.get(_Field.DONE, [])) if stored.get(_Field.RULES) == rules else set()

  @property
  def done(self) -> frozenset[str]:
    """
    The notes an earlier or this run settled for the commit.
    """
    return frozenset(self._done)

  def collect_leftovers(self) -> list[str]:
    """
    Collect the notes any cut-off run of this vault was writing.

    Notes:
      - Any other progress file of the repository untouched for thirty days is removed, whichever vault it
        belongs to.

    Returns:
      Vault-relative paths, each once.
    """
    found: dict[str, None] = {}
    for path in self._list_files():
      stored = self._read(path)
      found.update(dict.fromkeys(stored.get(_Field.WRITING, [])))

      # the commit of a file this old is retried by nobody any more
      try:
        if path != self._file and time.time() - path.stat().st_mtime > _STALE_AFTER_SEC:
          path.unlink()
      # waiver: best-effort boundary — a file that cannot be removed is met again by a later run
      except OSError:
        continue
    return list(found)

  def begin(self, rels: list[str]) -> None:
    """
    Remember the notes about to be written, before the first of them is.

    Guarantees:
      - When the call returns, the progress file names the notes as being written, beside every earlier write of
        the commit not settled yet.
      - A progress file that cannot be written keeps its earlier content, so the notes are then not on record.

    Notes:
      - Writes this run's progress file.

    Args:
      rels: Vault-relative paths of the notes.
    """

    # Contract:
    # When the call returns, the progress file names every given note as being written, beside each earlier write of
    # the commit not settled yet, so a run killed afterwards leaves them on record. A file that cannot be written
    # keeps its earlier content and nothing is raised: the given notes are then NOT on record.

    self._writing = list(dict.fromkeys([ *self._writing, *rels ]))
    self._save()

  def settle(self, rels: Iterable[str], handled: Iterable[str]) -> None:
    """
    Remember notes as settled and forget every write that is over.

    Notes:
      - Rewrites this run's progress file, and every other one of the vault that names a handled note as being
        written.

    Args:
      rels: Vault-relative paths of the notes that need nothing more for the commit.
      handled: Vault-relative paths of the notes this part went through, settled or not; a cut-off write of one of
        them, by whichever run, is over.
    """
    gone = set(handled)
    self._done.update(rels)
    self._writing = [ rel for rel in self._writing if rel not in gone ]
    self._save()

    # a leftover of another commit's run is over too, so no later run looks for it again
    for path in self._list_files():
      stored = self._read(path)
      if path != self._file and gone.intersection(stored.get(_Field.WRITING, [])):
        self._write(path, { **stored, _Field.WRITING: [ rel for rel in stored[_Field.WRITING] if rel not in gone ] })

  def finish(self) -> None:
    """
    Forget the run: nothing of it is left to do.

    Notes:
      - Removes this run's progress file.
    """
    try:
      self._file.unlink(missing_ok = True)
    # waiver: best-effort boundary — a file that stays only makes a repeated run for this commit skip its notes
    except OSError:
      pass

  def _list_files(self) -> list[Path]:
    """
    List the progress files of the repository.

    Returns:
      The files, sorted; empty when there is no such directory.
    """
    try:
      return sorted(self._folder / name for name in os.listdir(self._folder) if name.endswith(_SUFFIX))
    # waiver: best-effort boundary — an unreadable directory holds no memory
    except OSError:
      return []

  def _read(self, path: Path) -> dict:
    """
    Read one progress file of this vault.

    Args:
      path: The file.

    Returns:
      Its content; empty when it is absent, damaged or belongs to another vault.
    """
    try:
      stored = json.loads(path.read_bytes())
    # waiver: best-effort boundary — a damaged memory counts as none
    except (OSError, ValueError):
      return {}

    # guard: another vault's paths mean nothing here, and a foreign shape means nothing at all
    if not isinstance(stored, dict) or stored.get(_Field.VAULT) != self._vault:
      return {}
    for rels in ( stored.get(_Field.DONE), stored.get(_Field.WRITING) ):
      if not isinstance(rels, list) or not all(isinstance(rel, str) for rel in rels):
        return {}
    return stored

  def _save(self) -> None:
    """
    Write this run's own file.
    """
    self._write(self._file, { _Field.VAULT: self._vault, _Field.RULES: self._rules,
                              _Field.DONE: sorted(self._done), _Field.WRITING: self._writing })

  def _write(self, path: Path, content: dict) -> None:
    """
    Replace one progress file whole, so a run killed meanwhile leaves the old one.

    Args:
      path: The file.
      content: Its new content.
    """
    tmp = path.with_suffix(_TMP_SUFFIX)
    try:
      self._folder.mkdir(parents = True, exist_ok = True)
      # escaped to ASCII: a path holding an undecodable byte must not make the write itself raise
      tmp.write_bytes(json.dumps(content, ensure_ascii = True).encode())
      os.replace(tmp, path)
    # waiver: best-effort boundary — a memory that cannot be written costs repeated work, never the repaint
    except OSError:
      pass
