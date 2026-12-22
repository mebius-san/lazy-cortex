"""
Ownership guard for an inbox shared by more than one checkout.

An inbox reached through a symlink is one physical directory, so a repository cloned twice —
an interactive copy and a runtime copy — can end up with two daemons scanning it. Each daemon
keeps its own dedup keys and its own error ledger, so both dispatch a job for the same file
and the document is processed twice. This module detects that by evidence: two supervisor
units registered on this host resolving to one physical inbox.
"""
from __future__ import annotations

import socket
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import (  # pylint: disable=import-error
  DaemonKey,
  InboxGuardKey,
  InboxGuardKind,
  RoutineKey,
  RoutineType,
  SettingsFile,
  SettingsKey,
)

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


def _inbox_routines(repo: Path) -> dict[str, Path]:
  """
  Map each inbox routine of a repository to the real directory it scans.

  Notes:
    - The read is best-effort. This runs against every checkout registered on the host, so a
      neighbour with an unreadable or half-written settings file reads as registering no inbox
      routine instead of failing the whole guard for the checkout that asked.

  Args:
    repo: Repository root whose routine registry is read.

  Returns:
    Routine name to canonical absolute inbox path with symlinks resolved; empty when the
    repository registers no inbox routine or its settings cannot be read.
  """
  # waiver: deferred / late-bound local import per the plugin import style (avoids import cycles / optional deps)
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from lazy_settings import load_section  # pylint: disable=import-error
  try:
    registry = load_section(repo / SettingsFile.REL, SettingsKey.ROUTINES)
  except (OSError, ValueError):
    return {}
  out: dict[str, Path] = {}
  for name, cfg in registry.items():
    # guard: skip the _version sentinel and any non-dict routine value
    if not isinstance(cfg, dict):
      continue

    # guard: only an inbox routine scans a directory
    if cfg.get(RoutineKey.TYPE) != RoutineType.INBOX:
      continue
    rel = cfg.get(RoutineKey.INBOX_DIR)

    # guard: a routine without a string inbox path cannot be canonicalised
    if not isinstance(rel, str) or not rel:
      continue
    out[str(name)] = (repo / rel).resolve()
  return out


def check_inbox_collision(repo: Path | str, platform: str | None = None) -> list[dict]:
  """
  Report every other checkout on this host that drives the same physical inbox.

  Notes:
    - Only daemons installed on this host are visible. A checkout reachable from a second
      machine raises the same finding there, once that machine installs its own supervisor.

  Args:
    repo: Repository root whose inbox routines are being defended.
    platform: Optional `sys.platform` override, forwarded to the daemon registry.

  Returns:
    One finding dict per contested inbox carrying `InboxGuardKey` fields; empty when this
    checkout registers no inbox routine or no other daemon shares one.
  """

  # Domain(runtime.preflight):
  # # Physical-inbox collision across checkouts
  # A directory reached through a symlink can be the very same physical location for two
  # separate checkouts of one project — an interactive checkout and a checkout driving its own
  # daemon, say. Each checkout keeps its own record of what it has already handled, so neither
  # sees the other, and a file dropped into the shared location is picked up and acted on twice.
  # The only way to catch this ahead of time is by evidence, not configuration: every daemon
  # registered on the same machine is checked for whether it resolves, symlinks followed, to the
  # identical directory.

  # waiver: deferred / late-bound local import per the plugin import style (avoids import cycles / optional deps)
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from daemon_registry import RegistryRow, enumerate_local_daemons  # pylint: disable=import-error
  repo = Path(repo).resolve()
  mine = _inbox_routines(repo)

  # guard: nothing to contest without a local inbox routine
  if not mine:
    return []
  findings: list[dict] = []
  for row in enumerate_local_daemons(platform, repo = repo):
    other = Path(str(row[RegistryRow.REPO_ROOT])).resolve()

    # guard: this checkout's own supervisor unit is not a second daemon
    if other == repo:
      continue
    for other_name, other_inbox in _inbox_routines(other).items():
      for name, inbox in mine.items():
        # guard: different physical directories are independent
        if other_inbox != inbox:
          continue
        findings.append({
          InboxGuardKey.KIND: InboxGuardKind.COLLISION,
          InboxGuardKey.ROUTINE: name,
          InboxGuardKey.INBOX: str(inbox),
          InboxGuardKey.OTHER_REPO: str(other),
          InboxGuardKey.OTHER_ROUTINE: other_name,
          InboxGuardKey.DETAIL: (
            f"routine '{name}' scans {inbox}, also driven by '{other_name}' in {other}"
          ),
        })
  return findings


def check_inbox_collision_for_install(repo: Path | str, platform: str | None = None) -> list[dict]:
  """
  Run the collision check only where this checkout is authorized to run a daemon.

  Notes:
    - The authorization read mirrors the runtime daemon's own start gate: the host is the
      machine's short hostname lowercased, `daemon.run_here` keys are stripped and lowercased,
      and the mapped value must resolve to this very checkout.

  Args:
    repo: Repository root whose inbox routines are being defended.
    platform: Optional `sys.platform` override, forwarded to the collision check.

  Returns:
    `check_inbox_collision`'s findings when this checkout is the authorized daemon pairing for
    this host; empty when the daemon is disabled, the settings cannot be read, or
    `daemon.run_here` maps this host elsewhere or not at all — a daemon can never start there,
    so a shared inbox is uncontested by construction.
  """

  # Domain(runtime.preflight):
  # # A shared inbox is contested only by the authorized checkout
  # Checking for a shared inbox is only meaningful from the one checkout actually authorized to
  # run a daemon on this machine — the same pairing of hostname to checkout path the daemon's own
  # start gate reads before it will run at all. A checkout the mapping does not name, or names for
  # a different machine, can never start a daemon here, so nothing it scans is genuinely at risk
  # of being processed twice, and no finding is reported for it.

  # waiver: deferred / late-bound local import per the plugin import style (avoids import cycles / optional deps)
  # waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
  from lazy_settings import load_section  # pylint: disable=import-error
  repo = Path(repo).resolve()
  try:
    daemon = load_section(repo / SettingsFile.REL, SettingsKey.DAEMON)
  except (OSError, ValueError):
    return []

  # guard: a disabled daemon never contests an inbox
  if not daemon.get(DaemonKey.ENABLED):
    return []

  # the same two facts the daemon's own start gate matches against, normalised the same way
  host = socket.gethostname().split(".")[0].lower()
  gate = daemon.get(DaemonKey.RUN_HERE)
  mapped = { str(k).strip().lower(): v for k, v in gate.items() }.get(host) if isinstance(gate, dict) else None

  # guard: an unmapped or elsewhere-mapped host cannot start a daemon here — nothing to contest
  if mapped is None or Path(str(mapped)).expanduser().resolve() != repo:
    return []
  return check_inbox_collision(repo, platform)
