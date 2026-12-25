"""
Pytest plugin that makes a test run yield the CPU to the rest of the machine.

Every pytest process of a run, the controller and each xdist worker alike, lowers its own scheduling
priority, so interactive work on the same machine stays responsive. The automatic xdist worker count
is capped so that two CPUs stay free, and never drops below one worker. A worker count named
explicitly through the environment is left to xdist.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import _cpu_yield  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# CPUs left free of xdist workers when the worker count is automatic
RESERVED_CPUS = 2

# Environment variable through which the operator names the automatic worker count explicitly
XDIST_WORKERS_ENV = "PYTEST_XDIST_AUTO_NUM_WORKERS"


# ----------------------------------------------------------------------------------------
# waiver: pytest discovers hook implementations as module-level functions by name — they
# cannot be methods on a class in a `-p`-loaded plugin module
def pytest_configure() -> None:
  """
  Lower the priority of the process pytest is configuring.

  Runs in the controller and in every xdist worker, so the whole test run yields the CPU to the rest of the machine.

  Guarantees:
    - The process priority is only ever lowered, and to a fixed target rather than by a fixed step: a process that
      already runs at or below the target priority is left unchanged, so a worker that inherited the lowered
      priority from its controller is not lowered a second time.
    - A failure to change the priority never fails or aborts the test run.
  """

  # Contract:
  # The process priority is only ever lowered, and lowered to a fixed target rather than by a
  # fixed step: configuring a process that already runs at or below the target priority
  # changes nothing, so an xdist worker that inherited the lowered priority from its
  # controller is not lowered a second time.

  # Contract:
  # A failure to change the priority never fails or aborts the test run.

  # the controller and every xdist worker pass through here; children inherit the result
  _cpu_yield.lower_priority()


# ----------------------------------------------------------------------------------------
# waiver: pytest discovers hook implementations as module-level functions by name — they
# cannot be methods on a class in a `-p`-loaded plugin module
@pytest.hookimpl(tryfirst = True, optionalhook = True)
def pytest_xdist_auto_num_workers() -> int | None:
  """
  Cap the automatic xdist worker count so that CPUs stay free for the rest of the machine.

  Guarantees:
    - The returned worker count is never below one, whatever the number of CPUs.
    - When the operator names the automatic worker count through the environment, no count is returned and the
      choice is left to xdist.

  Returns:
    The number of CPUs minus two, at least one, or `None` when the environment names the worker count explicitly.
    From Python 3.13 the CPUs are those available to the process; before it, those of the whole machine.
  """

  # Contract:
  # The returned worker count is never below one, whatever the number of CPUs.

  # Contract:
  # When the operator names the automatic worker count through the environment, no count is
  # returned and the choice is left to xdist.

  # Domain(pytool.host-load):
  # # Automatic worker cap
  # A run that asks for an automatic number of parallel workers gets one worker per CPU,
  # minus two CPUs that stay free for the rest of the machine, and never fewer than one
  # worker. From Python 3.13 the CPUs counted are those the process may run on; an older
  # interpreter cannot report that and counts every CPU of the machine. The cap applies only
  # to the automatic count: a worker count the operator names explicitly — on the command
  # line or through the environment — is taken as given.

  # an explicit count in the environment is the operator's choice, so xdist resolves it itself
  if os.environ.get(XDIST_WORKERS_ENV):
    return None

  # the CPUs this process may actually run on are only reported from Python 3.13
  if sys.version_info >= (3, 13):
    # waiver: pylint resolves `os` against the running interpreter and does not follow the version test above,
    # so on Python 3.12 it reports the 3.13 function as missing; the call is only reached where it exists
    return max(1, (os.process_cpu_count() or 1) - RESERVED_CPUS)  # pylint: disable=no-member

  # an older interpreter falls back to the CPUs of the whole machine
  return max(1, (os.cpu_count() or 1) - RESERVED_CPUS)
