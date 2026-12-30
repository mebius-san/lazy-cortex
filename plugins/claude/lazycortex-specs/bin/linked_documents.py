"""
The documents outside the catalog whose links follow a move, as the command the settings name lists them.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The settings file under a settings root, and the setting naming the command.
_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_SPEC_SECTION = "spec"
_SETTING = "linked_documents"

# How the setting is named in a refusal.
_SETTING_NAME = f"{_SPEC_SECTION}.{_SETTING}"

# How much of a failed command's stderr a refusal quotes.
_STDERR_LIMIT = 240
# How undecodable bytes of a command's output are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"


# ----------------------------------------------------------------------------------------
class LinkedDocumentsError(OSError):
  """
  Refusal to move anything, because the documents linking into the catalog from outside cannot be listed.

  An `OSError`, so a caller that answers for a document it cannot read answers for this as well.
  """


def find_all(settings_root: Path) -> list[Path]:
  """
  List the documents outside the catalog whose links follow a move inside it.

  Guarantees:
    - Without the setting nothing is run and the list is empty.
    - A configured command that is missing, fails or answers with anything but a list of paths inside the checkout
      raises `LinkedDocumentsError`; the list is never empty or partial in its place.

  Args:
    settings_root: The directory whose settings file names the command, resolved.

  Returns:
    The documents, in the order the command prints them; a listed document need not exist.

  Raises:
    LinkedDocumentsError: When the setting is not a command, or the command is missing, fails or gives a wrong
      answer.
    spec_paths.SettingsError: When the settings file cannot be read as a JSON object.
  """

  # Domain(spec.links):
  # # Links from outside the catalog follow a move
  # Documents that live beside the catalog may link into it, and a move inside the catalog must not leave those
  # links dead. The catalog does not know such documents: the project names a command of the plugin that owns them,
  # and that command lists them at every move. Without the setting there are no such documents. With it, a command
  # that cannot be found or fails stops the move before anything is written, because a move made without the list
  # would silently break the links nobody listed.

  # Contract:
  # Without the setting NOTHING is run and the list is empty.

  # Contract:
  # A configured command that is missing, fails or answers with anything but a list of paths inside the checkout
  # raises `LinkedDocumentsError`; the list is NEVER empty or partial in its place.

  settings_path = settings_root / _SETTINGS_REL
  section = spec_paths.read_settings(settings_path).get(_SPEC_SECTION) if settings_path.is_file() else None

  # guard: the key is absent, so the project links nothing from outside
  if not isinstance(section, dict) or _SETTING not in section:
    return []
  command = section[_SETTING]

  # guard: a value that is no command must not pass for "nothing links from outside"
  if not isinstance(command, list) or not command or not all(isinstance(part, str) and part for part in command):
    raise LinkedDocumentsError(f"{_SETTING_NAME} is not a command: {json.dumps(command)}")

  # every path the command names, read from the settings root and kept inside the checkout
  checkout = spec_locator.query_checkout_toplevel(settings_root).resolve()
  documents = [ (settings_root / name).resolve() for name in _run(settings_root, command) ]
  for document in documents:
    # guard: a file outside the checkout is nobody's to edit
    if not document.is_relative_to(checkout):
      raise LinkedDocumentsError(f"{_SETTING_NAME} names a document outside the checkout: {document}")
  return documents


def _run(settings_root: Path, command: list[str]) -> list[str]:
  """
  Run the configured command and read the paths it prints.

  Args:
    settings_root: The directory the command runs in.
    command: The plugin's name, then the arguments of its CLI.

  Returns:
    The paths as printed.

  Raises:
    LinkedDocumentsError: When the plugin is not found, the command fails, or it prints no JSON list of paths.
  """
  try:
    cli = spec_paths.require_plugin_cli(command[0], settings_root)
  except RuntimeError as error:
    raise LinkedDocumentsError(f"{_SETTING_NAME}: {error}") from error

  # the command answers for the repository it runs in
  done = subprocess.run([ sys.executable, str(cli), *command[1:] ], cwd = str(settings_root), capture_output = True,
                        text = True, check = False, encoding = "utf-8", errors = _DECODE_ERRORS)

  # guard: a failed command listed nothing that can be trusted
  if done.returncode != 0:
    raise LinkedDocumentsError(f"{_SETTING_NAME}: {' '.join(command)} failed: exit={done.returncode} "
                               f"stderr={done.stderr.strip()[:_STDERR_LIMIT]}")

  # the answer is one JSON list of paths
  try:
    paths = json.loads(done.stdout)
  except json.JSONDecodeError as error:
    raise LinkedDocumentsError(f"{_SETTING_NAME}: {' '.join(command)} printed no JSON: {error}") from error

  # guard: any other JSON names no documents
  if not isinstance(paths, list) or not all(isinstance(path, str) and path for path in paths):
    raise LinkedDocumentsError(f"{_SETTING_NAME}: {' '.join(command)} printed no list of paths")
  return paths
