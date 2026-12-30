"""
Launcher of a live Claude session for a test job, the one command a job may run outside its sandbox.

Install copies this file and the plugin locator out of the plugin, to a place no job can write, and puts the
interpreter on its first line. Nothing the caller sets in the environment decides what code runs.
"""
from __future__ import annotations

import os
import pwd
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# The locator lies beside this file; an isolated interpreter does not look there by itself.
sys.path.insert(0, str(Path(__file__).resolve().parent))
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import plugin_locator  # noqa: E402

# The exit code and the line of a refusal, the same as the `live-session` verb gives
REFUSED_EXIT = 78
_NOT_INSTALLED = "lazy-live-session: refused: lazycortex-core is not installed for {}"
# The core plugin and its command-line file
_CORE_PLUGIN = "lazycortex-core"
_CORE_CLI = "bin/lazycortex-core"
_VERB = "live-session"
# The search path the launcher itself trusts, and the variable the caller's own is handed over in
_TRUSTED_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
_CALLER_PATH_ENV = "LAZYCORTEX_CALLER_PATH"
_PATH_ENV = "PATH"
_LANG_ENV = "LANG"
_DEFAULT_LANG = "en_US.UTF-8"


def build_env() -> dict[str, str]:
  """
  Build the environment the session is started from.

  Guarantees:
    - Nothing but the caller's language and search path is taken over, the latter under a name of its own.
    - The home folder and the user are the account's own, whatever the caller's environment says.

  Returns:
    The environment, with the account's data from the password database.

  Raises:
    KeyError: If the password database has no entry for the account.
  """

  # Contract:
  # Of the caller's environment only the language and the search path are taken over, the search path only under
  # `LAZYCORTEX_CALLER_PATH`, so nothing else the caller sets decides what code runs.

  # Contract:
  # The home folder and the user come from the password database, never from the caller, who could point them at
  # settings of its own making.

  user = pwd.getpwuid(os.getuid())
  return {
    "HOME": user.pw_dir, "USER": user.pw_name, "LOGNAME": user.pw_name, "SHELL": user.pw_shell or "/bin/sh",
    _LANG_ENV: os.environ.get(_LANG_ENV, _DEFAULT_LANG), _PATH_ENV: _TRUSTED_PATH,
    _CALLER_PATH_ENV: os.environ.get(_PATH_ENV, ""),
  }


def main(argv: list[str]) -> int:
  """
  Hand the call over to the core plugin installed for the checkout.

  Notes:
    - The environment of this process is replaced, also when the call is refused.

  Args:
    argv: The arguments of the `live-session` verb.

  Returns:
    The refusal code when no core plugin is installed; otherwise the process is replaced and nothing returns.

  Raises:
    KeyError: If the password database has no entry for the account.
    OSError: If the core plugin cannot be started.
  """
  env = build_env()

  # git, which the lookup below runs, must not see the caller's environment either
  os.environ.clear()
  os.environ.update(env)

  # the registry of installs names the code to run, never the working copy
  root = plugin_locator.installed_plugin_root(_CORE_PLUGIN, Path.cwd(), Path(env["HOME"]))

  # guard: without an install there is no trusted code to run
  if root is None:
    print(_NOT_INSTALLED.format(Path.cwd()), file = sys.stderr)
    return REFUSED_EXIT
  os.execve(sys.executable, [ sys.executable, "-I", str(root / _CORE_CLI), _VERB, *argv ], env)
  return REFUSED_EXIT


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
