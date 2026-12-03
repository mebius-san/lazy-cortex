#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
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
import html_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_install_phases import (  # noqa: E402
  OVERLAYS,
  OVERLAYS_REL,
  OverlaysPhase,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from html_atomic_write import AtomicWriter  # noqa: E402


# Name of the verb, shown in its usage text and in front of an error.
_PROG = "lazycortex-html rewrite-overlay-stubs"

# The stub an earlier install wrote, by the topic word as it stood in its header; frozen text, recognised only by
# equality.
_OLD_TOPICS = { "markup": "markup guidelines", "css": "CSS guidelines" }
_OLD_STUB = ( "# Project additions to {header_topic}\n"
              "\n"
              "This file refines `{canon}`, the canon the lazycortex-html plugin ships, and is read after it.\n" )

# Encoding of an overlay.
_ENCODING = "utf-8"

# What became of one overlay.
_STATE_REWRITTEN = "rewritten"
_STATE_UNTOUCHED = "untouched"

# Keys of a printed result line.
_RESULT_PATH = "path"
_RESULT_STATE = "state"

# Exit codes: the work done or the condition held, the condition of `--check` not held, and an overlay that cannot
# be read or written.
_EXIT_OK = 0
_EXIT_NO_MATCH = 1
_EXIT_ERROR = 2


# ----------------------------------------------------------------------------------------
class OverlayStubError(Exception):
  """
  Error for an overlay that cannot be read or written.
  """


# ----------------------------------------------------------------------------------------
class StubRewriter:
  """
  Rewriter of the overlay stubs an earlier install wrote into the stub install writes now.
  """

  def __init__(self, repo: Path) -> None:
    """
    Prepare the rewrite for one repository.

    Args:
      repo: Root of the repository whose overlays are looked at.
    """

    # the folder of the overlays
    self._dir: Path = repo / OVERLAYS_REL

  def find_all_old(self) -> list[tuple[Path, str]]:
    """
    Find every overlay that still holds, byte for byte, the stub an earlier install wrote.

    Notes:
      - Reads the overlay files.

    Returns:
      Each such overlay with the stub install writes now for its topic, in the order of the topics.

    Raises:
      OverlayStubError: If an overlay that is there cannot be read.
    """

    # an overlay is old only while it equals the earlier stub of its topic exactly
    found: list[tuple[Path, str]] = []
    for name, topic, canon in OVERLAYS:
      path = self._dir / name

      # guard: an overlay that is not there is install's to write, not this verb's
      if not path.is_file():
        continue

      # the text as it stands
      try:
        text = path.read_bytes().decode(_ENCODING)
      except (OSError, UnicodeError) as error:
        raise OverlayStubError(f"cannot read {path}: {error}") from error
      if text == _OLD_STUB.format(header_topic = _OLD_TOPICS[topic], canon = canon):
        found.append(( path, OverlaysPhase.build_stub_content(topic) ))
    return found

  def rewrite_all(self) -> dict[Path, str]:
    """
    Rewrite every overlay that still holds the stub an earlier install wrote.

    Guarantees:
      - An overlay whose text differs from the earlier stub by any byte is never written: the consumer owns it.
      - A second run writes nothing.

    Notes:
      - Reads the overlay files and replaces each old stub in one step, so an overlay never holds a part of the new
        text.

    Returns:
      What became of each overlay that is there, by its path: `rewritten` or `untouched`.

    Raises:
      OverlayStubError: If an overlay cannot be read or written.
    """

    # Contract:
    # An overlay whose text differs from the earlier stub by any byte is never written, and a second run writes
    # nothing: an overlay the consumer edited is the consumer's.

    # the old stubs take the current text
    rewritten = dict(self.find_all_old())
    for path, text in rewritten.items():
      # guard: an overlay takes the new text in one step, or keeps its bytes and the failure is raised
      if not AtomicWriter.write_verified(path, text.encode(_ENCODING)):
        raise OverlayStubError(f"cannot write {path}")

    # every overlay that is there is named with what became of it
    present = [ self._dir / name for name, _topic, _canon in OVERLAYS if ( self._dir / name ).is_file() ]
    return { path: _STATE_REWRITTEN if path in rewritten else _STATE_UNTOUCHED for path in present }


def main(argv: list[str]) -> int:
  """
  Run the `rewrite-overlay-stubs` verb and print one JSON line per overlay.

  Notes:
    - Writes the result lines to standard output, and a one-line error to standard error.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    0 after the rewrite; with `--check`, 0 when an old stub is left and 1 when none is; 2 after a one-line error.

  Raises:
    SystemExit: With exit status 2 when the command line cannot be parsed, and 0 when it asks for its help text.
  """

  # the repository the verb works in, and whether it only tells if a rewrite is due
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = _PROG, description = "Rewrite the untouched overlay stubs an earlier "
                                                               "install wrote into the current stub text.")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None, help = "directory inside the repository (default: the current one)")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true", help = "exit 0 when an old stub is left, 1 when none is")
  args = parser.parse_args(argv)

  # an overlay that cannot be read or written stops the verb with one line
  repo = html_locator.query_repo_root(args.cwd)
  rewriter = StubRewriter(repo)
  try:
    # a check only tells whether an old stub is left
    if args.check:
      return _EXIT_OK if rewriter.find_all_old() else _EXIT_NO_MATCH

    # each overlay's line names it relative to the repository root
    for path, state in rewriter.rewrite_all().items():
      print(json.dumps({ _RESULT_PATH: path.relative_to(repo).as_posix(), _RESULT_STATE: state }))
  except OverlayStubError as error:
    sys.stderr.write(f"{_PROG}: {error}\n")
    return _EXIT_ERROR
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
