"""
Seed one numeric settings value as an install seed that later installs refresh until the operator changes it.

Backs the `seed-value` verb of the `lazycortex-core` CLI.
"""
from __future__ import annotations

import argparse
import json
import math

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import settings_cli  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from agent_models_seed import SeedState  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SeedKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from lazy_settings import load_tracked_section, save_section  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from seeded_value import is_seed  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The separator between the entry and the leaf of a `--key` path.
_KEY_SEP = "."
# Field names of the JSON line the verb prints.
_OUTCOME = "outcome"
_KEY = "key"
_MESSAGE = "message"
# The outcome word of a refused run.
_REFUSED = "error"



# ----------------------------------------------------------------------------------------
class SeedValueError(ValueError):
  """
  Refusal of a seed run: the settings file or the path to the seeded key cannot be used.
  """
  pass


def _judge(present: bool, recorded: object, shipped: int | float) -> SeedState:
  """
  Decide what a seed run does with the value recorded under the seeded key.

  Args:
    present: Whether the key is present at all.
    recorded: The recorded value, meaningful only when `present`.
    shipped: The shipped default the seed carries.

  Returns:
    The verdict for the key.
  """

  # Domain(install.reconciliation):
  # # A numeric seed stays refreshable until the operator touches it
  # A numeric limit the installer writes records the shipped default it came from beside the value in effect. An
  # absent key gets the shipped default. A seed whose value still equals the default it recorded is untouched: it
  # stays as it is while that default is current and follows the default when it moves. A bare number, or a seed
  # whose value no longer equals the default it recorded, is the operator's pin and is never rewritten.

  # an absent key takes the shipped default
  if not present:
    return SeedState.ADDED

  # a bare value, or a seed edited away from the default it recorded, is the operator's pin
  if not is_seed(recorded) or recorded[SeedKey.VALUE] != recorded[SeedKey.SEEDED_FROM]:
    return SeedState.KEPT_LOCAL

  # an untouched seed is current or follows the shipped default
  return SeedState.UNCHANGED if recorded[SeedKey.VALUE] == shipped else SeedState.REFRESHED


def seed(settings: Path, section: str, key_path: list[str], value: int | float) -> str:
  """
  Seed one numeric value into a section of a tracked settings file.

  An absent key receives the shipped default as an install seed, and a seed still equal to the default it recorded
  follows that default when it moves. The operator's own value is left as it is.

  Guarantees:
    - A bare value, or a seed whose `value` differs from its `seeded_from`, is never rewritten.
    - The file stays byte-identical for every verdict other than `added` and `refreshed`.
    - An entry on the path to the key that is absent or not an object is refused with `SeedValueError`, never
      created.

  Notes:
    - Writes the tracked settings file only for the verdicts `added` and `refreshed`; a section the file does not
      carry yet is created then.

  Args:
    settings: Tracked settings file to seed.
    section: Top-level section that holds the key.
    key_path: Keys from the section down to the seeded key, the last one being the key itself.
    value: The shipped default to seed.

  Returns:
    The verdict word: `added`, `unchanged`, `refreshed` or `kept-local`.

  Raises:
    SeedValueError: If the key path is empty, the section is not an object, an entry on the path is absent or not
      an object, or the file does not parse.
    RightsWriteError: If a routine's process writes a settings file that grants rights.
  """

  # Contract:
  # A bare value, or a seed whose `value` differs from its `seeded_from`, is the operator's pin and MUST NEVER be
  # rewritten, and the file MUST stay byte-identical for every verdict other than `added` and `refreshed`.

  # Contract:
  # An entry on the path to the key that is absent or not an object MUST be refused with `SeedValueError`, never
  # created, so a seed never invents an expert or any other entry the operator did not register.

  # guard: a seed needs a key to seed
  if not key_path:
    raise SeedValueError("an empty key path names no value")

  # the section as the tracked file stores it, a fresh stub when absent; a file that does not parse is refused
  try:
    stored = load_tracked_section(settings, section)
  except ValueError as error:
    raise SeedValueError(f"{settings}: {error}") from error

  # guard: a section that is not an object holds no key to seed
  if not isinstance(stored, dict):
    raise SeedValueError(f"{section}: expected an object, got {stored!r}")

  # walk down to the object that holds the key; every entry on the way must already exist
  node = stored
  for depth, name in enumerate(key_path[:-1]):
    child = node.get(name)
    # guard: a missing or non-object entry is never created by a seed
    if not isinstance(child, dict):
      raise SeedValueError(f"{section}.{_KEY_SEP.join(key_path[:depth + 1])}: no such entry to seed into")
    node = child

  # the verdict decides whether the file is written at all
  leaf = key_path[-1]
  state = _judge(leaf in node, node.get(leaf), value)
  if state in ( SeedState.ADDED, SeedState.REFRESHED ):
    node[leaf] = { SeedKey.VALUE: value, SeedKey.SEEDED_FROM: value }
    save_section(settings, section, stored)

  # the verdict word the caller reports
  return str(state)


def _parse_number(raw: str) -> int | float:
  """
  Parse the `--value` argument as a positive finite number.

  Args:
    raw: The argument text.

  Returns:
    The number, an int when the text spells a whole number.

  Raises:
    SeedValueError: If the text is not a positive finite number.
  """
  # the text is read as JSON, so `57` stays an int and `12.5` a float
  try:
    number = json.loads(raw)
  except ValueError as error:
    raise SeedValueError(f"--value: expected a positive number, got {raw!r}") from error

  # guard: a bool, a non-number, an infinite or a non-positive value is never a limit
  if isinstance(number, bool) or not isinstance(number, ( int, float )) or not math.isfinite(number) or number <= 0:
    raise SeedValueError(f"--value: expected a positive number, got {raw!r}")
  return number


def cmd_seed_value(argv: list[str]) -> int:
  """
  Run the `seed-value` verb and report its verdict as one JSON line.

  Notes:
    - Prints one JSON line to stdout: the verdict, or the refusal with its reason.
    - Writes the targeted settings file as `seed` does.

  Args:
    argv: Argument vector after the verb name (section, `--key`, `--value`, optional `--cwd` or `--home`).

  Returns:
    Process exit code: `0` on any verdict, `1` when the run is refused.

  Raises:
    SystemExit: If the arguments do not parse.
    RightsWriteError: If a routine's process writes a settings file that grants rights.
  """
  # the section, the key and the value are required; the file follows the settings-set convention
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core seed-value")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("section")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--key", required = True,
                      help = "Key to seed; the segment after the last dot is the key, the rest names its entry")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--value", required = True, help = "The shipped default, a positive number")
  scope = parser.add_mutually_exclusive_group()
  # waiver: argparse CLI signature and help strings, not domain keys
  scope.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  # waiver: argparse CLI signature and help strings, not domain keys
  scope.add_argument("--home", action = "store_true", help = "Target ~/.claude/lazy.settings.json instead")
  args = parser.parse_args(argv)

  # Decision: the leaf is the segment after the LAST dot and everything before it names one entry, not a split on
  # every dot — expert keys carry dots of their own (`claude-plugin.developer`), so a full split would walk into
  # entries that do not exist.

  # the entry and the key it holds, or the key alone when it sits right in the section
  key_path = args.key.rsplit(_KEY_SEP, 1)

  # a refusal is one JSON line naming its reason, never a traceback
  try:
    settings = settings_cli.resolve_settings_path(args.cwd, home = args.home, section = args.section)
    state = seed(settings, args.section, key_path, _parse_number(args.value))
  except SeedValueError as error:
    print(json.dumps({ _OUTCOME: _REFUSED, _KEY: args.key, _MESSAGE: str(error) }))
    return 1

  # the verdict goes back for the caller's report
  print(json.dumps({ _OUTCOME: state, _KEY: args.key }))
  return 0
