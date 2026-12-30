"""
The verbs of requests and of the upstream mirror, handed over to the `lazycortex-pilot` plugin that owns them.

A project that has not been migrated yet still names these verbs in its settings. Each of them runs the verb of the
same name of the `lazycortex-pilot` CLI, so both plugins answer with one implementation.
"""
from __future__ import annotations

import argparse
import json
import os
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


# The plugin that owns the verbs, by the name of its CLI.
_PILOT_CLI = "lazycortex-pilot"

# The one line a verb answers with while that plugin is not there.
_MISSING_TEXT = "{verb}: nothing done, install or update the lazycortex-pilot plugin: it owns requests and upstream"

# What a document's attachments are while no plugin answers for requests, in the shape its readers expect.
_NO_REQUESTS: dict[str, list[str]] = { "requests": [] }

# The value of `os.name` on Windows, where a process cannot be replaced in place.
_WINDOWS = "nt"


def _forward(verb: str, argv: list[str]) -> int | None:
  """
  Run a verb of the `lazycortex-pilot` CLI in place of this process.

  Args:
    verb: The verb.
    argv: The verb's arguments, passed on unchanged.

  Returns:
    None when the plugin, or its CLI, is not there and nothing was run; the CLI's exit code on Windows. Otherwise the
    call does not return: the process has become the CLI.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # the plugin is looked up for the repository the call is about: `--cwd`, else the file it names, else the cwd
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(add_help = False, allow_abbrev = False)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", nargs = "?", default = None)
  named, others = parser.parse_known_args(argv)
  file = next(( Path(name) for name in others if Path(name).is_file() ), None)
  start = named.cwd or ( file.resolve().parent if file is not None else None )
  try:
    cli = spec_paths.find_plugin_cli(_PILOT_CLI, spec_locator.query_repo_root(start))
  except RuntimeError as error:
    sys.stderr.write(f"{verb}: {error}\n")
    return None

  # guard: the plugin is not installed for this repository
  if cli is None:
    return None
  command = [ sys.executable, str(cli), verb, *argv ]

  # Decision: replace this process, not run a child under it -- arguments, both streams, the exit code and every
  # signal then reach the verb by themselves, with no relay that could lose one. Windows starts a second process and
  # ends this one at once, losing the exit code, so there the CLI runs as a child.

  # whatever this process has buffered goes out before it ends
  if os.name != _WINDOWS:
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, command)
  return subprocess.run(command, check = False).returncode


def _forward_or_tell(verb: str, argv: list[str]) -> int:
  """
  Run a verb of the `lazycortex-pilot` CLI, or say that the plugin is missing.

  Args:
    verb: The verb.
    argv: The verb's arguments.

  Returns:
    0 when the plugin is not there: nothing is changed, and one line on stdout says so. The CLI's exit code
    otherwise.

  Raises:
    OSError: When the CLI cannot be started.
  """

  # Domain(spec.requests):
  # # Requests and upstream wait while their plugin is missing
  # Requests and the mirror of upstream sources belong to a plugin of their own. A project may already have the new
  # version of the catalog's plugin and not that one. Until it is installed, nothing is opened, applied or
  # fetched: every such step only says that the plugin is missing and counts as done, so a request waits unchanged
  # and no routine is reported as broken.

  # the plugin's own answer, when it is there to give one
  done = _forward(verb, argv)

  # guard: the verb ran, and its answer is the answer
  if done is not None:
    return done
  print(_MISSING_TEXT.format(verb = verb))
  return 0


def main_open(argv: list[str]) -> int:
  """
  Run `open-request`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("open-request", argv)


def main_apply(argv: list[str]) -> int:
  """
  Run `apply-request`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("apply-request", argv)


def main_list(argv: list[str]) -> int:
  """
  Run `list-requests`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("list-requests", argv)


def main_routing_fold(argv: list[str]) -> int:
  """
  Run `routing-fold`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("routing-fold", argv)


def main_upstream_tick(argv: list[str]) -> int:
  """
  Run `upstream-tick`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("upstream-tick", argv)


def main_upstream_doctor(argv: list[str]) -> int:
  """
  Run `upstream-doctor`.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 with one line on stdout when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """
  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  return _forward_or_tell("upstream-doctor", argv)


def main_attachments(argv: list[str]) -> int:
  """
  Run `request-attachments`.

  Guarantees:
    - Without the `lazycortex-pilot` plugin the answer is still one JSON object of the verb's own shape, with an
      empty `requests` list, and the exit code is 0.

  Args:
    argv: The verb's arguments, passed on unchanged.

  Returns:
    The exit code of the `lazycortex-pilot` verb; 0 when that plugin is not there.

  Raises:
    OSError: When the CLI cannot be started.
  """

  # Contract:
  # Without the `lazycortex-pilot` plugin the answer MUST still be one JSON object of the verb's own shape, with an
  # empty `requests` list, and the exit code 0: a review reads it as the context of a document's writer.

  # waiver: subcommand name of the sibling CLI, the name this entry is routed by
  done = _forward("request-attachments", argv)

  # guard: the verb ran, and its answer is the answer
  if done is not None:
    return done
  print(json.dumps(_NO_REQUESTS))
  return 0
