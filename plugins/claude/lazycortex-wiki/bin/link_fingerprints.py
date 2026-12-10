from __future__ import annotations

import hashlib
import json
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import textfile as _textfile  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Sequence


# Directory, under the repository root, holding one fingerprint file per scope.
_STORE_REL = ".runtime/lazy-wiki/link-fingerprints"

# Suffix of a scope's fingerprint file.
_STORE_SUFFIX = ".json"

# Encoding the store file is read in.
_ENCODING = "utf-8"

# Keys of the canonical record the fingerprint is computed over.
_KEY_NODE       = "node"
_KEY_CANDIDATES = "candidates"
_KEY_PINS       = "pins"
_KEY_CURRENT    = "current"

# Separators of the canonical JSON: no whitespace, so equal records give equal bytes.
_CANONICAL_SEPARATORS = ( ",", ":" )

# Indent of the store file, kept readable for an operator who opens it.
_STORE_INDENT = 2


# ----------------------------------------------------------------------------------------
class LinkFingerprintStore:
  """
  Per-machine record of the input fingerprint of each node's last landed link job, one file per scope.

  Guarantees:
    - A store that is absent, unreadable or malformed answers every lookup with `None`, so a broken store only
      costs a link job that may be redundant, never one that is owed.
  """

  # Contract:
  # A store file that is absent, unreadable, not valid JSON or not a JSON object answers every lookup with
  # `None`, so a broken store only costs a link job that may be redundant, never one that is owed.

  def __init__(self, *, repo: Path, scope_id: str) -> None:
    """
    Bind the store to one scope of one repository.

    Args:
      repo: Repository root the node paths are relative to.
      scope_id: Scope whose nodes the store records.
    """
    # the scope's own file under the repository's runtime directory
    self._path = Path(repo) / _STORE_REL / f"{scope_id}{_STORE_SUFFIX}"

  @property
  def path(self) -> Path:
    """
    The scope's fingerprint file.
    """
    return self._path

  def find_fingerprint(self, rel: str) -> str | None:
    """
    Return the fingerprint recorded for one node.

    Args:
      rel: Repo-relative POSIX path of the node.

    Returns:
      The recorded fingerprint, or `None` when the node has none or the store cannot be read.
    """
    value = self._read_all().get(rel)
    return value if isinstance(value, str) else None

  def record(self, rel: str, fingerprint: str | None) -> None:
    """
    Record one node's fingerprint, keeping every other node's.

    Notes:
      - Rewrites the scope's fingerprint file and creates its directory when missing.

    Args:
      rel: Repo-relative POSIX path of the node.
      fingerprint: The fingerprint to record; `None` removes the node's record.

    Raises:
      OSError: When the store's directory or file cannot be written.
    """
    entries = self._read_all()

    # the node's entry is set or dropped; the others stay as they were
    if fingerprint is None:
      entries.pop(rel, None)
    else:
      entries[rel] = fingerprint

    # the whole file is rewritten in one atomic step
    self._path.parent.mkdir(parents = True, exist_ok = True)
    text = json.dumps(entries, indent = _STORE_INDENT, sort_keys = True, ensure_ascii = False) + "\n"
    _textfile.TextFile(path = self._path).write(text)

  @staticmethod
  def compute_fingerprint(*,
                          node_input: str,
                          candidates: list[tuple[str, str | None]],
                          pins: dict,
                          current: Sequence[tuple[str, str | None]] = ()) -> str:
    """
    Fingerprint the input a link curator decides one node from.

    Args:
      node_input: The node's content with what linking writes removed.
      candidates: The node's shortlist in order, each path with its catalog entry text, `None` when unlisted.
      pins: The node's operator pins.
      current: The node's current See-also targets outside the shortlist, each with its catalog entry text, `None`
        when unlisted.

    Returns:
      A lowercase hex SHA-256 digest; equal inputs give equal digests.
    """
    record = {
      _KEY_NODE:       node_input,
      _KEY_CANDIDATES: [ [ path, entry ] for path, entry in candidates ],
      _KEY_PINS:       pins,
      _KEY_CURRENT:    [ [ path, entry ] for path, entry in current ],
    }
    canonical = json.dumps(record, sort_keys = True, separators = _CANONICAL_SEPARATORS, ensure_ascii = False)
    return hashlib.sha256(canonical.encode(_ENCODING)).hexdigest()

  def _read_all(self) -> dict[str, str]:
    """
    Read every recorded fingerprint.

    Returns:
      The recorded entries; empty when the file is absent, unreadable or malformed.
    """
    # a store that cannot be read records nothing
    try:
      data = json.loads(self._path.read_text(encoding = _ENCODING))
    except (OSError, UnicodeError, ValueError):
      return {}

    # guard: anything but an object records nothing
    if not isinstance(data, dict):
      return {}
    return { key: value for key, value in data.items() if isinstance(value, str) }
