from __future__ import annotations

import argparse
import json
import sys

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import DaemonKey, GitConfigKey, SettingsFile, SettingsKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import write_canonical_json  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import find_tracked_local_only  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# Exit code of a listing that finds no ignored key.
_EXIT_NOTHING = 1
# Exit code of a run that could not read or write the tracked settings file.
_EXIT_ERROR = 2
# The one ignored key whose value is reported: the operator carries the command over by hand.
_COMMAND_KEY = ( SettingsKey.DAEMON, DaemonKey.GIT, GitConfigKey.POST_PUSH_HOOK )
# What the operator is told once keys were dropped.
_NOTE = (f"These keys enabled nothing in {SettingsFile.REL} and were not copied anywhere. To enable one, set it "
         f"yourself in {SettingsFile.LOCAL_REL} of the checkout that needs it; whatever governs jobs belongs to the "
         "checkout the daemon runs from.")



# ----------------------------------------------------------------------------------------
class ReportKey:
  """
  Field names of the JSON objects the `settings-ignored` verb prints.

  Attributes:
    IGNORED: The ignored keys the tracked file records, dotted.
    DROPPED: The ignored keys removed from the tracked file, dotted.
    FILE: The tracked settings file the keys were found in.
    OVERLAY: The local overlay the keys count from.
    NOTE: What the operator does to enable a dropped key, or null when none was dropped.
    COMMANDS: The recorded post-push command under its dotted key; left out when the tracked file records none.
  """

  # The ignored keys the tracked file records, dotted.
  IGNORED = "ignored"
  # The ignored keys removed from the tracked file, dotted.
  DROPPED = "dropped"
  # The tracked settings file the keys were found in.
  FILE = "file"
  # The local overlay the keys count from.
  OVERLAY = "overlay"
  # What the operator does to enable a dropped key, or null when none was dropped.
  NOTE = "note"
  # The recorded post-push command under its dotted key; left out when the tracked file records none.
  COMMANDS = "commands"



# ----------------------------------------------------------------------------------------
class IgnoredSettings:
  """
  Keys a checkout's tracked settings file records although they count only from the local overlay.

  Attributes:
    repo: Root of the checkout whose tracked settings file is read.
  """

  def __init__(self, *, repo: Path) -> None:
    """
    Bind the lookup to a checkout.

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

  def find(self) -> list[tuple[str, ...]]:
    """
    Name the ignored keys the tracked settings file records.

    Notes:
      - Reads the tracked settings file from disk on every call.

    Returns:
      Each recorded key as its path of keys, in the order the local-only key list gives; empty when the file is
      missing.

    Raises:
      ValueError: If the tracked file is not valid JSON or its top level is not a JSON object.
      OSError: If the tracked file cannot be read.
    """
    return find_tracked_local_only(self.tracked_path)

  def find_commands(self) -> dict[str, object]:
    """
    Read the post-push command the tracked settings file records.

    Notes:
      - Reads the tracked settings file from disk on every call.

    Returns:
      The recorded value under its dotted key; empty when the file does not record the key.

    Raises:
      ValueError: If the tracked file is not valid JSON or its top level is not a JSON object.
      OSError: If the tracked file cannot be read.
    """
    # guard: a file that does not record the key has no command to report
    if _COMMAND_KEY not in self.find():
      return {}

    # the key is recorded, so every step down to it is an object
    # waiver: stdlib encoding idiom
    node = json.loads(self.tracked_path.read_text(encoding = "utf-8"))
    for part in _COMMAND_KEY:
      node = node[part]
    return { ".".join(_COMMAND_KEY): node }

  def drop(self) -> list[str]:
    """
    Remove the ignored keys from the tracked settings file.

    Guarantees:
      - No local overlay is ever created or changed, in this checkout or in any other.
      - Only the tracked file of this checkout is written, and only when it records an ignored key.
      - Every other key of the file keeps its value and its place, except an object inside a section that the
        removal leaves empty: it goes too, while the section stays.

    Notes:
      - Rewrites the tracked settings file when it records an ignored key.

    Returns:
      The removed keys, dotted.

    Raises:
      ValueError: If the tracked file is not valid JSON or its top level is not a JSON object.
      OSError: If the tracked file cannot be read or written.
    """

    # Contract:
    # No local overlay is ever created or changed, in this checkout or in any other: a job can write the tracked
    # file, and a copy would turn its text into the operator's consent.

    # Contract:
    # Only the tracked file of this checkout is written, and only when it records an ignored key. The daemon
    # checkout's tracked file is never touched, because a change there dirties its tree and halts the daemon.

    # Contract:
    # Every key of the tracked file other than the ignored ones keeps its value and its place. The one exception is
    # an object inside a section that the removal leaves empty: it is removed too, while the section itself stays.

    # Domain(settings.versioning):
    # # A machine-only key in the shared settings is reported, never adopted
    # The keys that count only from a machine's own overlay may still turn up in the shared settings file: an old
    # setup left them there, or a job or anyone with access to the repository wrote them. Nothing tells the two
    # apart, so such a value never becomes a right by itself. It enables nothing, setup and audit name the key and
    # not its value, and one cleanup removes it from the shared file. The one exception is the command run after a
    # push: it is shown in full, both when it is reported and when the cleanup removes it, so that the operator can
    # carry it into the machine's overlay by hand. Nothing copies it there. Only the operator enables a key, by
    # writing it into the overlay of the machine that needs it.

    found = self.find()

    # guard: a file that records no ignored key is left as it is
    if not found:
      return []

    # every key leaves the file in one write
    # waiver: stdlib encoding idiom
    raw = json.loads(self.tracked_path.read_text(encoding = "utf-8"))
    for key_path in found:
      self._remove(raw, key_path)
    write_canonical_json(self.tracked_path, raw)
    return [ ".".join(key_path) for key_path in found ]

  @staticmethod
  def _remove(raw: dict, key_path: tuple[str, ...]) -> None:
    """
    Remove one key from the tracked settings, with any object inside its section the removal leaves empty.

    Args:
      raw: The tracked file's top-level object, changed in place.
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


def cmd_settings_ignored(argv: list[str]) -> int:
  """
  Run the `settings-ignored` subcommand: list or drop the tracked keys that count only from the local overlay.

  Guarantees:
    - The only value printed is the recorded one of `daemon.git.post_push_hook`, whole, under `commands`, both by the
      listing and by `--drop`; the field is left out when the tracked file does not record the key.
    - No other key's value is ever printed.

  Notes:
    - Prints one JSON object to stdout; with `--drop`, rewrites the tracked settings file when it records such a key.

  Args:
    argv: Argument vector after the subcommand name (optional `--drop` and `--cwd`).

  Returns:
    Process exit code: 0 after `--drop`, or when the listing names a key; 1 when the listing is empty; 2 with one
    line on stderr when the tracked file cannot be read or written.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """

  # Contract:
  # The only value ever printed is the recorded one of `daemon.git.post_push_hook`, whole, under `commands`, both by
  # the listing and by `--drop`, which reads it before removing it. The field is left out when the tracked file does
  # not record the key. The value of any other key is NEVER printed: it may hold endpoints and the names of token
  # variables.

  # the verb's command line: the removal switch and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core settings-ignored")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--drop", action = "store_true", help = "Remove the ignored keys from the tracked file")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)
  settings = IgnoredSettings(repo = query_repo_root(args.cwd))

  # a removal reports what is gone and how to enable it; a listing names the keys and the post-push command
  try:
    # the command is read before the removal takes it out of the file
    commands = settings.find_commands()
    shown = { ReportKey.COMMANDS: commands } if commands else {}
    if args.drop:
      dropped = settings.drop()
      print(json.dumps({ ReportKey.DROPPED: dropped, ReportKey.FILE: SettingsFile.REL,
                         ReportKey.OVERLAY: SettingsFile.LOCAL_REL, ReportKey.NOTE: _NOTE if dropped else None,
                         **shown }))
      return 0
    ignored = [ ".".join(key_path) for key_path in settings.find() ]
  except (ValueError, OSError) as error:
    print(f"lazycortex-core settings-ignored: {error}", file = sys.stderr)
    return _EXIT_ERROR

  # the exit code tells a caller whether there is anything to report
  print(json.dumps({ ReportKey.IGNORED: ignored, ReportKey.FILE: SettingsFile.REL, **shown }))
  return 0 if ignored else _EXIT_NOTHING
