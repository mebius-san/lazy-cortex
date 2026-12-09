from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from install_cli import evaluate_run_here, read_run_here_entry  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import find_tracked_local_only  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from runtime_state import atomic_write_text  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The directory that marks a git checkout.
_GIT_DIR = ".git"
# The `daemon.run_here` verdict naming another checkout of this repository on this host.
_OTHER_CHECKOUT = "not-this-checkout"
# Exit code of a `--check` run that finds nothing left to move.
_EXIT_NOTHING = 1
# Exit code of a run that could not read or write a settings file.
_EXIT_ERROR = 2



# ----------------------------------------------------------------------------------------
class ReportKey:
  """
  Field names of the JSON report the `settings-localize` verb prints.

  Attributes:
    TRACKED: The local-only keys the tracked file recorded, dotted.
    OVERLAYS: One entry per local overlay the run filled.
    PATH: The file an overlay entry names.
    COPIED: The keys copied into that overlay, dotted.
    KEPT: The keys that overlay already held, dotted, left as they were.
    DAEMON: The daemon checkout's verdict and path.
    STATE: The verdict word of the daemon entry.
    REMOVED: The keys removed from the tracked file, dotted.
  """

  # The local-only keys the tracked file recorded, dotted.
  TRACKED = "tracked"
  # One entry per local overlay the run filled.
  OVERLAYS = "overlays"
  # The file an overlay entry names.
  PATH = "path"
  # The keys copied into that overlay, dotted.
  COPIED = "copied"
  # The keys that overlay already held, dotted, left as they were.
  KEPT = "kept"
  # The daemon checkout's verdict and path.
  DAEMON = "daemon"
  # The verdict word of the daemon entry.
  STATE = "state"
  # The keys removed from the tracked file, dotted.
  REMOVED = "removed"



# ----------------------------------------------------------------------------------------
class DaemonState:
  """
  Verdict words of the daemon entry beyond the `daemon-run-here` verdicts it passes through.

  Attributes:
    COPIED: The daemon checkout is another checkout on this host and its overlay was filled.
    MISSING: The daemon checkout this host names is not a git checkout; its overlay was not written.
  """

  # The daemon checkout is another checkout on this host and its overlay was filled.
  COPIED = "copied"
  # The daemon checkout this host names is not a git checkout; its overlay was not written.
  MISSING = "missing"



# ----------------------------------------------------------------------------------------
class SettingsLocalizer:
  """
  Mover of the keys that count only from the local overlay out of a checkout's tracked settings file.

  The values are copied into the local overlay of the checkout and of the daemon checkout this host names for it,
  then removed from the tracked file of the checkout alone.

  Attributes:
    repo: Root of the checkout whose tracked settings file is read and emptied of the keys.
  """

  def __init__(self, *, repo: Path) -> None:
    """
    Bind the move to the checkout whose tracked settings file holds the keys.

    Args:
      repo: Root of the checkout.
    """
    # the checkout whose tracked file is read and emptied of the keys
    self.repo: Path = repo

  @property
  def tracked_path(self) -> Path:
    """
    The checkout's tracked settings file.
    """
    return self.repo / SettingsFile.REL

  def find_tracked(self) -> list[tuple[str, ...]]:
    """
    Name the local-only keys the checkout's tracked settings file still records.

    Returns:
      Each recorded key as its path of keys, in the order the local-only key list gives.

    Raises:
      ValueError: If the tracked file is not valid JSON or its top level is not a JSON object.
    """
    return find_tracked_local_only(self.tracked_path)

  def find_daemon_root(self) -> tuple[str, Path | None]:
    """
    Resolve the daemon checkout whose local overlay also receives the keys.

    Guarantees:
      - A checkout is returned only when this host's `daemon.run_here` entry names another git checkout; this
        checkout and a path that is not a git checkout are never returned.

    Returns:
      The verdict and the checkout: `copied` with the daemon checkout when this host's `daemon.run_here` entry names
      another git checkout; `missing` with no checkout when it names a path that is not a git checkout; otherwise
      the `daemon-run-here` verdict (`run-here`, `unset`, `invalid-shape`, `not-this-host`) with no checkout.

    Raises:
      ValueError: If the tracked or the local overlay settings file is not valid JSON or its top level is not a JSON
        object.
    """

    # Contract:
    # A checkout is returned only when this host's `daemon.run_here` entry names another git checkout; this checkout
    # and a path that is not a git checkout are never returned.

    state = evaluate_run_here(self.repo)

    # guard: only another checkout on this host has an overlay of its own to fill
    if state != _OTHER_CHECKOUT:
      return state, None

    # the path this host's entry names, with a leading `~` expanded
    _, mapped = read_run_here_entry(self.repo)
    root = Path(str(mapped)).expanduser()

    # guard: a path that is not a git checkout has no settings the daemon reads
    if not (root / _GIT_DIR).exists():
      return DaemonState.MISSING, None
    return DaemonState.COPIED, root

  def run(self) -> dict[str, object]:
    """
    Move every recorded local-only key from the tracked settings file into the local overlays.

    Guarantees:
      - A value an overlay already holds is never overwritten; inside an object only the keys the overlay lacks
        are added.
      - A copied value is never altered, apart from the version stamp of a whole section, which an overlay never
        takes.
      - Only the tracked file of this checkout is written; the daemon checkout's tracked file is never touched.
      - Nothing is written when a file cannot be read or an overlay holds a non-object where a key must go.
      - A key leaves the tracked file only after every overlay holds its value.
      - Every other key of each file keeps its value and its place.

    Returns:
      The report: the recorded keys, per overlay the keys copied and the keys kept, the daemon checkout's verdict
      and path, and the keys removed from the tracked file.

    Raises:
      ValueError: If a settings file is not valid JSON, its top level is not a JSON object, or an overlay holds a
        non-object where a key must be placed; nothing is written then.
      OSError: If a settings file cannot be read or written.
    """

    # Contract:
    # A value an overlay already holds is never overwritten; inside an object only the keys the overlay lacks are
    # added.

    # Contract:
    # A copied value is never altered: a switch the tracked file records as off stays off in the overlay. Only the
    # version stamp of a whole section is left behind.

    # Contract:
    # The daemon checkout's tracked settings file is never written; only its local overlay is.

    # Contract:
    # Nothing is written when any file cannot be read or any overlay holds a non-object where a key must go.

    # Contract:
    # A key leaves the tracked file only after every overlay holds its value, so an interrupted run loses no value.

    # Contract:
    # Every key of each file other than the moved ones keeps its value and its place.

    # Domain(settings.versioning):
    # # Moving the machine-only keys out of the shared settings
    # The keys that count only from a machine's own overlay are moved there in one explicit step. Each value the
    # shared file records is copied into the overlay of this checkout, and into the overlay of the checkout the
    # daemon runs from on this host when that is another checkout. A value an overlay already holds wins and is
    # kept; values are moved unchanged, so a confinement switched off stays off. Only then is the value removed from
    # this checkout's shared file. The daemon's own shared file is never written, because a change there dirties the
    # daemon's tree and halts it; it receives the removal through git.

    tracked = self.find_tracked()
    state, daemon_root = self.find_daemon_root()

    # the overlays to fill: this checkout's, and the daemon checkout's when it is another one
    roots = [ self.repo ] + ( [ daemon_root ] if daemon_root is not None else [] )
    raw = self._read(self.tracked_path)
    overlays = { root: self._read(root / SettingsFile.LOCAL_REL) for root in roots }
    before = { root: copy.deepcopy(doc) for root, doc in overlays.items() }

    # every recorded value goes into every overlay before anything is written
    entries: list[dict[str, object]] = []
    for root, doc in overlays.items():
      copied: list[str] = []
      kept: list[str] = []
      for key_path in tracked:
        added = self._fill(doc, key_path, self._read_value(raw, key_path))
        ( copied if added else kept ).append(".".join(key_path))
      entries.append({ ReportKey.PATH: str(root / SettingsFile.LOCAL_REL),
                       ReportKey.COPIED: copied, ReportKey.KEPT: kept })

    # each overlay that changed is written first, so the values exist there before the tracked file drops them
    for root, doc in overlays.items():
      if doc != before[root]:
        self._write(root / SettingsFile.LOCAL_REL, doc)

    # the tracked file loses every recorded key, in one write
    if tracked:
      for key_path in tracked:
        self._remove(raw, key_path)
      self._write(self.tracked_path, raw)

    # the report names what moved where
    dotted = [ ".".join(key_path) for key_path in tracked ]
    return {
      ReportKey.TRACKED: dotted,
      ReportKey.OVERLAYS: entries,
      ReportKey.DAEMON: { ReportKey.STATE: state, ReportKey.PATH: str(daemon_root) if daemon_root else None },
      ReportKey.REMOVED: dotted,
    }

  @staticmethod
  def _read(path: Path) -> dict:
    """
    Parse one settings layer as a JSON object, keeping its key order.

    Args:
      path: The settings layer; it need not exist.

    Returns:
      The layer's top-level object, empty when the file is missing or empty.

    Raises:
      ValueError: If the layer is not valid JSON or its top level is not a JSON object.
      OSError: If the layer cannot be read.
    """

    # guard: a missing layer records nothing
    if not path.exists():
      return {}

    # the layer's content; an empty file reads as an empty object
    # waiver: stdlib encoding idiom
    doc = json.loads(path.read_text(encoding = "utf-8") or "{}")

    # guard: a layer that is not an object cannot take keys
    if not isinstance(doc, dict):
      raise ValueError(f"{path}: settings layer is not a JSON object")
    return doc

  @staticmethod
  def _write(path: Path, doc: dict) -> None:
    """
    Write one settings layer back in the form the settings writer uses.

    Args:
      path: The settings layer; its directory is created when missing.
      doc: The layer's top-level object.

    Raises:
      OSError: If the layer cannot be written.
    """
    path.parent.mkdir(parents = True, exist_ok = True)
    atomic_write_text(path, json.dumps(doc, indent = 2, sort_keys = False) + "\n")

  @staticmethod
  def _read_value(raw: dict, key_path: tuple[str, ...]) -> object:
    """
    Read the value a key path names in the tracked layer, without its version stamp for a whole section.

    Args:
      raw: The tracked layer's top-level object.
      key_path: A key path the layer records.

    Returns:
      The recorded value; a whole section without its version stamp.
    """
    node: object = raw
    for part in key_path:
      node = node[part] if isinstance(node, dict) else None

    # a whole section carries the version stamp of the tracked layer, which the overlay never takes
    if len(key_path) == 1 and isinstance(node, dict):
      return { key: value for key, value in node.items() if key != SettingsKey.VERSION }
    return node

  @classmethod
  def _fill(cls, doc: dict, key_path: tuple[str, ...], value: object) -> bool:
    """
    Place one value into an overlay, adding only what the overlay does not hold.

    Args:
      doc: The overlay's top-level object, changed in place.
      key_path: Where the value goes.
      value: The tracked value.

    Returns:
      True when anything was added, False when the overlay already held the whole value.

    Raises:
      ValueError: If the overlay holds a non-object on the way to the key, or at the key where the tracked value is
        an object.
    """
    node = doc
    for part in key_path[:-1]:
      child = node.setdefault(part, {})

      # guard: a non-object on the way is the operator's value and cannot hold the key
      if not isinstance(child, dict):
        raise ValueError(f"local overlay holds {'.'.join(key_path[:key_path.index(part) + 1])} as a non-object; "
                         f"it cannot take {'.'.join(key_path)}")
      node = child

    # an absent key takes the whole value; two objects are merged key by key; anything else is the overlay's
    leaf = key_path[-1]
    if leaf not in node:
      node[leaf] = copy.deepcopy(value)
      return True

    # guard: an overlay non-object where the tracked object goes would drop that object with nothing to replace it
    if isinstance(value, dict) and not isinstance(node[leaf], dict):
      raise ValueError(f"local overlay holds {'.'.join(key_path)} as a non-object; "
                       "it cannot take the tracked object")
    if isinstance(node[leaf], dict) and isinstance(value, dict):
      return cls._fill_missing(node[leaf], value)
    return False

  @classmethod
  def _fill_missing(cls, dst: dict, src: dict) -> bool:
    """
    Add to an overlay object every key of a tracked object it lacks, at every depth.

    Args:
      dst: The overlay's object, changed in place.
      src: The tracked object.

    Returns:
      True when any key was added.
    """
    added = False
    for key, value in src.items():
      # an absent key is copied; two objects are merged deeper; the overlay's value otherwise stays
      if key not in dst:
        dst[key] = copy.deepcopy(value)
        added = True
      elif isinstance(dst[key], dict) and isinstance(value, dict):
        added = cls._fill_missing(dst[key], value) or added
    return added

  @staticmethod
  def _remove(raw: dict, key_path: tuple[str, ...]) -> None:
    """
    Remove one key from the tracked layer, with any object inside its section the removal leaves empty.

    Args:
      raw: The tracked layer's top-level object, changed in place.
      key_path: The key to remove; a path of one key removes the whole section.
    """
    # the objects on the way, outermost first
    chain = [ raw ]
    for part in key_path[:-1]:
      chain.append(chain[-1][part])
    chain[-1].pop(key_path[-1], None)

    # an object below the section that the removal emptied goes too; the section itself stays
    for depth in range(len(chain) - 1, 1, -1):
      if not chain[depth]:
        chain[depth - 1].pop(key_path[depth - 1], None)


def cmd_settings_localize(argv: list[str]) -> int:
  """
  Run the `settings-localize` subcommand: move the local-only keys out of the tracked settings file.

  Without `--check` the keys are copied into the local overlays and removed from the tracked file, and a JSON report
  is printed. With `--check` nothing is written and `{"tracked": [...]}` is printed.

  Args:
    argv: Argument vector after the subcommand name (optional `--check` and `--cwd`).

  Returns:
    Process exit code: 0 after a move, or on `--check` when the tracked file records a local-only key; 1 on
    `--check` when it records none; 2 with one line on stderr when a settings file cannot be read or written, or an
    overlay blocks a key — nothing is written then.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the read-only switch and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core settings-localize")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--check", action = "store_true",
                      help = "Only list the local-only keys the tracked file holds")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)
  localizer = SettingsLocalizer(repo = query_repo_root(args.cwd))

  # a check lists the recorded keys and answers by exit code; a run moves them
  try:
    if args.check:
      tracked = [ ".".join(key_path) for key_path in localizer.find_tracked() ]
      print(json.dumps({ ReportKey.TRACKED: tracked }))
      return 0 if tracked else _EXIT_NOTHING
    print(json.dumps(localizer.run()))
  except (ValueError, OSError) as error:
    print(f"lazycortex-core settings-localize: {error}", file = sys.stderr)
    return _EXIT_ERROR
  return 0
