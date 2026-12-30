"""
Move of a checkout's provider settings to the per-provider stop boundaries and the explicit billing kind.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  FULL_PERCENT, DaemonKey, RateLimitGuardKey, SettingsFile, SettingsKey,
)
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import write_canonical_json  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_env import CLAUDE_PROVIDER, ProviderBilling, ProviderKey  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pathlib import Path


# The guard's retired key: the subscription's boundary as a share of one
_OLD_THRESHOLD = "warning_utilization_threshold"
# How many digits of a converted percent are kept, so a share like 0.97 gives a whole number
_PERCENT_DIGITS = 6
# Exit code of a check that finds nothing to move
_EXIT_NOTHING = 1
# Exit code of a run that could not read or write a settings file
_EXIT_ERROR = 2



# ----------------------------------------------------------------------------------------
class ReportKey:
  """
  Field names of the JSON object the `settings-provider-spend` verb prints.

  Attributes:
    CHANGES: What each settings file has to change, or changed, by file.
    DROPPED: The retired boundaries that were no usable share and left no boundary behind, by file.
  """

  # What each settings file has to change, or changed, by file.
  CHANGES = "changes"
  # The retired boundaries that were no usable share and left no boundary behind, by file.
  DROPPED = "dropped"


def migrate_boundary(raw: dict) -> tuple[list[str], list[str]]:
  """
  Move the retired share threshold of one settings document to the Claude subscription's stop boundary.

  A boundary already set for the subscription is kept, and the retired key only goes. A retired value that is no
  usable share leaves no boundary behind.

  Notes:
    - Rewrites `raw` in place.

  Args:
    raw: One settings file as parsed.

  Returns:
    One line per change, then the names of the retired keys dropped without a boundary; both empty when the document
    never set the retired key.
  """
  daemon = raw.get(SettingsKey.DAEMON)
  guard = daemon.get(DaemonKey.RATE_LIMIT_GUARD) if isinstance(daemon, dict) else None

  # guard: the file never set the retired key
  if not isinstance(guard, dict) or _OLD_THRESHOLD not in guard:
    return [], []
  share = guard.pop(_OLD_THRESHOLD)
  name = ".".join((SettingsKey.DAEMON, DaemonKey.RATE_LIMIT_GUARD, _OLD_THRESHOLD))
  new = ".".join(
    (SettingsKey.DAEMON, DaemonKey.RATE_LIMIT_GUARD, RateLimitGuardKey.STOP_AT_PERCENT, CLAUDE_PROVIDER))
  boundaries = guard.get(RateLimitGuardKey.STOP_AT_PERCENT)

  # guard: the new boundary is already set, so the old one only goes
  if isinstance(boundaries, dict) and CLAUDE_PROVIDER in boundaries:
    return [ f"{name} removed, {new} already set" ], []

  # the old key also took a number written as text
  try:
    percent = 0.0 if isinstance(share, bool) else float(share) * FULL_PERCENT
  except (TypeError, ValueError, OverflowError):
    percent = 0.0

  # guard: the value stopped every job or broke the pump, so the shipped boundary takes over
  if percent <= 0 or math.isnan(percent):
    return [ f"{name} removed" ], [ name ]

  # a share above one never stopped anything before the window was spent, and neither does a full hundred
  percent = min(round(percent, _PERCENT_DIGITS), FULL_PERCENT)
  if not isinstance(boundaries, dict):
    boundaries = guard[RateLimitGuardKey.STOP_AT_PERCENT] = {}
  boundaries[CLAUDE_PROVIDER] = int(percent) if percent == int(percent) else percent
  return [ f"{name} moved to {new}" ], []


def migrate_billing(raw: dict) -> list[str]:
  """
  Mark every provider entry of one settings document that names no billing kind as an API.

  Notes:
    - Rewrites `raw` in place.

  Args:
    raw: One settings file as parsed.

  Returns:
    One line per provider changed.
  """
  # every provider written before the billing kind existed is paid by the token
  section = raw.get(SettingsKey.PROVIDERS)
  changes = []
  for name, entry in section.items() if isinstance(section, dict) else ():
    # guard: not a provider, or its billing kind is already named
    if str(name).startswith("_") or not isinstance(entry, dict) or ProviderKey.BILLING in entry:
      continue
    entry[ProviderKey.BILLING] = ProviderBilling.API
    changes.append(f"{SettingsKey.PROVIDERS}.{name}.{ProviderKey.BILLING} set to {ProviderBilling.API}")
  return changes


def migrate(repo: Path, *, is_dry: bool) -> dict:
  """
  Move a checkout's tracked and local settings to the per-provider stop boundaries and the explicit billing kind.

  A settings file that cannot be read leaves both files as they were.

  Notes:
    - Rewrites each settings file that has something to change, unless the run is dry.

  Args:
    repo: Repository root whose settings files are moved.
    is_dry: When True, only report.

  Returns:
    The changes of each file and the retired boundaries dropped from it, keyed by the `ReportKey` fields.

  Raises:
    ValueError: If a settings file is not valid JSON or not a JSON object.
    OSError: If a settings file cannot be read or written.
    RightsWriteError: If a routine's process rewrites a settings file that grants rights.
  """
  # both files are read and judged before either is written, so an unreadable one leaves both as they were
  pending: list[tuple[Path, dict]] = []
  report: dict[str, dict] = { ReportKey.CHANGES: {}, ReportKey.DROPPED: {} }
  for rel in (SettingsFile.REL, SettingsFile.LOCAL_REL):
    path = repo / rel

    # guard: the checkout has no such file
    if not path.is_file():
      continue
    raw = json.loads(path.read_text(encoding = "utf-8"))

    # guard: the file holds no settings
    if not isinstance(raw, dict):
      raise ValueError(f"{rel}: not a JSON object")
    changes, dropped = migrate_boundary(raw)

    # providers count from the local overlay alone, and one in the tracked file is another cleanup's to remove
    if rel == SettingsFile.LOCAL_REL:
      changes += migrate_billing(raw)

    # only a file with something to change is written and reported
    if changes:
      pending.append(( path, raw ))
      report[ReportKey.CHANGES][rel] = changes
    if dropped:
      report[ReportKey.DROPPED][rel] = dropped

  # a check only reports
  for path, raw in pending if not is_dry else ():
    write_canonical_json(path, raw)
  return report


def cmd_settings_provider_spend(argv: list[str]) -> int:
  """
  Run the `settings-provider-spend` subcommand: move the provider settings and print the report as JSON.

  Args:
    argv: Argument vector after the subcommand name (optional `--check`, optional `--cwd`).

  Returns:
    Process exit code: 0 on success, 1 when `--check` finds nothing to move, 2 when a settings file cannot be read or
    written.

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the dry-run switch and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core settings-provider-spend")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--check", action = "store_true", help = "Only report what would change")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)

  # an unreadable file is one line, not a trace
  try:
    report = migrate(query_repo_root(args.cwd), is_dry = args.check)
  except (ValueError, OSError) as error:
    print(f"lazycortex-core settings-provider-spend: {error}", file = sys.stderr)
    return _EXIT_ERROR

  # a check tells by its exit code whether the step is owed
  print(json.dumps(report))
  return _EXIT_NOTHING if args.check and not report[ReportKey.CHANGES] else 0
