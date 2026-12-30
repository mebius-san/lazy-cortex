from __future__ import annotations

import hashlib
import os
import plistlib
import shlex
import sys
from pathlib import Path
from xml.parsers.expat import ExpatError

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
import runtime_state  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The directory macOS starts services from at boot, before anyone logs in; only root writes it.
SYSTEM_DIR = Path("/Library/LaunchDaemons")
# The launchd domain of the services started at boot.
SYSTEM_DOMAIN = "system"
# Where a rendered plist waits for the operator, under the home directory and outside every place a job may write.
_STAGE_REL = Path(".local") / "share" / "lazycortex" / "daemon-units"
# The plist key naming the user a system service runs as.
_USER_NAME = "UserName"
# Where root checks the plist before it goes live: only root writes there, and launchd starts nothing from it.
PROOF_DIR = Path("/private/var/db")
# The core CLI file beside this module, run as the daemon's own user inside the operator's command.
_CORE_CLI = Path(__file__).resolve().parent / "lazycortex-core"
# The tool that changes the account of a step, by its absolute path so no other program can stand in for it.
_SUDO = "/usr/bin/sudo"
# What the operator's command says when the plist waiting for it is not the one it was composed for.
_STALE_COMMAND = "This command is out of date and changed nothing; run /lazy-core.daemon-setup again."
# The shell function of the operator's command that runs a step as the daemon's own user.
_AS_OWNER = "own"
# The launchd control tool, by the absolute path root runs it under.
_LAUNCHCTL = "/bin/launchctl"



# ----------------------------------------------------------------------------------------
class UnitAction:
  """
  Action words of the `daemon-unit` verb.

  Attributes:
    SYNC: Bring the unit current and make the supervisor run it.
    RELEASE: Take the unit started at login away, unless a job runs under it.
    DRAIN: Wait until launchd knows the checkout's label in neither domain.
    REMOVE: Leave the checkout without a unit.
    RESTART: Restart the daemon under the unit it has.
    STATUS: Report which unit supervises the checkout and whether its daemon runs.
  """

  # Bring the unit current and make the supervisor run it.
  SYNC = "sync"
  # Take the unit started at login away, unless a job runs under it.
  RELEASE = "release"
  # Wait until launchd knows the checkout's label in neither domain.
  DRAIN = "drain"
  # Leave the checkout without a unit.
  REMOVE = "remove"
  # Restart the daemon under the unit it has.
  RESTART = "restart"
  # Report which unit supervises the checkout and whether its daemon runs.
  STATUS = "status"



# ----------------------------------------------------------------------------------------
class SystemService:
  """
  The launchd service that starts one checkout's daemon at boot, seen from the operator's own account.

  Responsibilities:
    - Compare the installed plist with a rendered one.
    - Compose the command lines with which the operator installs, refreshes or removes the service.

  Notes:
    - Nothing here runs a command or writes the system directory; only the operator's command does.

  Attributes:
    root: Checkout the daemon runs in.
    label: The launchd label of the checkout's unit.
    home: Home directory of the operator.
  """

  def __init__(self, root: Path, label: str, *, home: Path) -> None:
    """
    Bind the service to a checkout, its label and the operator's home.

    Args:
      root: Checkout the daemon runs in.
      label: The launchd label of the checkout's unit.
      home: Home directory of the operator.
    """
    self.root: Path = root
    self.label: str = label
    self.home: Path = home

  @property
  def path(self) -> Path:
    """
    Location of the installed plist.
    """
    return SYSTEM_DIR / f"{self.label}.plist"

  @property
  def staged_path(self) -> Path:
    """
    Location of the rendered plist that waits for the operator's command.
    """
    return self.home / _STAGE_REL / f"{self.label}.plist"

  @property
  def target(self) -> str:
    """
    The launchd service target of the checkout's label at boot.
    """
    return f"{SYSTEM_DOMAIN}/{self.label}"

  def is_installed(self) -> bool:
    """
    Report whether a plist of this checkout is installed for the start at boot.

    Notes:
      - Checks for the file; changes nothing.

    Returns:
      True when the plist file is there.
    """
    return self.path.is_file()

  def read(self) -> dict | None:
    """
    Read the installed plist.

    Notes:
      - Reads the file; changes nothing.

    Returns:
      Its content; None when there is no plist, or it cannot be read as one.
    """
    return _read_plist(self.path)

  def is_current(self, text: str) -> bool:
    """
    Report whether the installed plist says the same as a rendered one.

    Guarantees:
      - Only the content counts: a difference in comments or layout alone is no difference.

    Notes:
      - Reads the installed plist; changes nothing.

    Args:
      text: The rendered plist.

    Returns:
      True when the installed plist carries the same keys and values.
    """

    # Contract:
    # Only the plist's keys and values count. A rendered text that differs in comments or layout alone matches, so
    # a plugin update that rewords the template never asks the operator for a password.

    return self.read() == plistlib.loads(text.encode("utf-8"))

  def stage(self, text: str) -> None:
    """
    Put a rendered plist where the operator's command takes it from.

    Notes:
      - Writes the file under the operator's home, creating its directory if needed.

    Args:
      text: The rendered plist.

    Raises:
      OSError: If the file cannot be written.
    """
    self.staged_path.parent.mkdir(parents = True, exist_ok = True)
    runtime_state.atomic_write_text(self.staged_path, text)

  def unstage(self) -> None:
    """
    Drop the plist left for the operator's command, if one is there.

    Notes:
      - Deletes the file.

    Raises:
      OSError: If the file cannot be removed.
    """
    self.staged_path.unlink(missing_ok = True)

  def compose_install(self, text: str) -> str:
    """
    Compose the command with which the operator installs or refreshes the service.

    Guarantees:
      - Root runs nothing but system tools: the launchd tool and those that check and place the plist.
      - The plugin's own code runs as the daemon's user, and never while a password given for this command still lets
        that user become root.
      - A plist that is not the rendered one never reaches the directory launchd starts services from.
      - A command whose plist is gone or replaced stops before any daemon is touched.
      - The checkout's other daemon is gone before this one is loaded, and running the command again after an
        interruption completes it.
      - Any account that may use the password tool can run it; the daemon stays its owner's.

    Notes:
      - Composing runs and writes nothing.
      - The command is bound to the user and the interpreter of the composing process.

    Args:
      text: The rendered plist, already staged.

    Returns:
      One shell command line.
    """

    # Contract:
    # Root MUST run nothing but the tools of the system. Code from a directory a user or a job can write runs as the
    # daemon's own user, and NEVER while a password given for this command still lets that user become root.

    # Contract:
    # The plist is judged by the digest of the rendered text on a copy only root can write, one of this run alone,
    # outside the directory launchd starts services from. A staged file changed in the meantime NEVER reaches that
    # directory, not even when the command breaks off.

    # Contract:
    # The plist is judged before any daemon is stopped, so a command that is out of date or was already run stops
    # with the running daemon untouched.

    # Contract:
    # Every step that touches the daemon's own unit runs as the account the command was composed for, whichever
    # account runs the command, so the daemon found and stopped is always that account's.

    # Contract:
    # No step loads a daemon before every other daemon of the checkout is gone, and the whole line can be run again
    # after it stopped at any step.

    # Domain(install.reconciliation):
    # # Moving a daemon between the start at login and the start at boot
    # A service started at boot belongs to the machine, so only the operator, with a password, can install or
    # remove it. The password is asked and the prepared file is checked before anything is stopped. Then the old
    # service is taken down and its file removed, the wait for the old daemon to exit follows, and only then the
    # new service is put in place and started. At no moment do two daemons serve one checkout, not even after a
    # reboot in the middle, because the old file is gone before the new one lands. A move that broke off leaves at
    # most no daemon at all, and running the same command again completes it.
    # The file is compared with the one the command was made for, because it decides which account the service runs
    # under. A command that is out of date fails that check and leaves the running daemon alone.

    path, digest = shlex.quote(str(self.path)), hashlib.sha256(text.encode("utf-8")).hexdigest()
    stale = f"{{ echo {shlex.quote(_STALE_COMMAND)} >&2; exit 1; }}"
    return self._compose([
      # each run proves a copy of its own, so a second run at the same time cannot change or remove it
      f"proof=$(/usr/bin/mktemp -d {shlex.quote(str(PROOF_DIR / f'{self.label}.XXXXXX'))})",
      "trap '/bin/rm -rf \"$proof\"' EXIT",
      f'{_AS_OWNER} /bin/cat {shlex.quote(str(self.staged_path))} > "$proof/unit"',
      f'echo "{digest}  $proof/unit" | /usr/bin/shasum -a 256 -c - || {stale}',
      *self._compose_stop(UnitAction.RELEASE),
      f'/bin/mv -f "$proof/unit" {path}',
      f"{_LAUNCHCTL} bootstrap {SYSTEM_DOMAIN} {path}",
      self._compose_core(UnitAction.SYNC),
    ])

  def compose_removal(self, *, resync: bool) -> str:
    """
    Compose the command with which the operator removes the service.

    Guarantees:
      - Root runs nothing but system tools: the launchd tool and the removal of the plist.
      - The service is gone before the daemon is started at login, and running the command again after an
        interruption completes it.

    Notes:
      - Composing runs and writes nothing.
      - The command is bound to the user and the interpreter of the composing process.
      - Without `resync` the command stops the daemon even while it runs a job: such a checkout must not go on
        working.

    Args:
      resync: Whether the daemon is then installed for the start at login; otherwise the checkout is left without
        a unit.

    Returns:
      One shell command line.
    """

    # Contract:
    # Root MUST run nothing but the tools of the system. The service and its file are gone before any other daemon of
    # the checkout is loaded, and the whole line can be run again after it stopped at any step.

    return self._compose([
      *self._compose_stop(UnitAction.RELEASE if resync else UnitAction.REMOVE),
      f"/bin/rm -f {shlex.quote(str(self.path))}",
      self._compose_core(UnitAction.SYNC if resync else UnitAction.REMOVE),
    ])

  @staticmethod
  def _compose(steps: list[str]) -> str:
    """
    Compose the command line that runs the steps under one password.

    Notes:
      - The line is bound to the user of the composing process.

    Args:
      steps: The shell steps, run as root one after another until one fails.

    Returns:
      One shell command line.
    """
    # a password remembered from an earlier command is dropped, and with a command the same flag remembers none, so
    # the steps that run as the daemon's own user find no way to become root
    own = f'{_AS_OWNER}() {{ {_SUDO} -u "#{os.getuid()}" -H "$@"; }}'
    script = "; ".join([ "set -e", "umask 022", own, *steps ])
    return f"{_SUDO} -k; {_SUDO} -k /bin/sh -c {shlex.quote(script)}"

  def _compose_stop(self, action: str) -> list[str]:
    """
    Compose the steps that leave the checkout without a running daemon.

    Args:
      action: The action word that takes the unit started at login away.

    Returns:
      The steps in order: the unit started at login, the service started at boot and the wait for both.
    """
    # a service that is not loaded fails the bootout, which is no reason to stop; the wait after it decides
    bootout = f"{_LAUNCHCTL} bootout {shlex.quote(self.target)} 2>/dev/null || :"
    return [ self._compose_core(action), bootout, self._compose_core(UnitAction.DRAIN) ]

  def _compose_core(self, action: str) -> str:
    """
    Compose one call of the core CLI, which runs as the daemon's own user.

    Notes:
      - The call names the interpreter of the composing process.

    Args:
      action: The action word of the `daemon-unit` verb.

    Returns:
      The shell-quoted call.
    """
    # waiver: the core CLI's own command line, not domain keys
    words = [ sys.executable, str(_CORE_CLI), "daemon-unit", action, "--repo-root", str(self.root) ]
    return f"{_AS_OWNER} {shlex.join(words)}"


def is_own_unit(path: Path, *, home: Path) -> bool:
  """
  Report whether an installed system plist runs as the user a home directory belongs to.

  Notes:
    - Reads the file and looks up the home's owner; changes nothing.

  Args:
    path: The installed plist.
    home: Home directory of the asking user.

  Returns:
    True when the service runs as that user; False for another account, or a file that names none.
  """
  content = _read_plist(path)

  # guard: a file that cannot be read as a plist belongs to nobody known
  if content is None:
    return False
  try:
    return content.get(_USER_NAME) == home.owner()
  # guard: a home that is not there, or whose owner has no account, claims no service
  except (OSError, KeyError):
    return False


def _read_plist(path: Path) -> dict | None:
  """
  Read a plist file.

  Notes:
    - Reads the file; changes nothing.

  Args:
    path: The file.

  Returns:
    Its content; None when the file is missing, cannot be read, or is not a plist holding a mapping.
  """
  try:
    content = plistlib.loads(path.read_bytes())
  # guard: a file that is no readable plist has no content to judge
  except (OSError, ValueError, ExpatError):
    return None
  return content if isinstance(content, dict) else None
