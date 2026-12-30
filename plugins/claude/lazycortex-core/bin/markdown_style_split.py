from __future__ import annotations

import argparse
import json
import sys

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import SettingsFile  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from plugin_locator import query_repo_root  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from json_canon import write_canonical_json  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterator
  from pathlib import Path


# Exit code of a `--check` run that finds no slot waiting.
_EXIT_NOTHING = 1
# Exit code of a run that could not read or write a settings file.
_EXIT_ERROR = 2
# The key that names a list of protocol references at any depth of the settings object.
_PROTOCOLS_KEY = "protocols"
# The key of a review class entry that names the class.
_CLASS_KEY = "class"



# ----------------------------------------------------------------------------------------
class ProtocolRef:
  """
  Protocol references the split renames or places.

  Attributes:
    OLD: The removed core markdown protocol.
    CALLOUTS: The part of the operator <-> dispatcher channel.
    SIGNALS: The part of the spec experts' signals.
    PROSE: The part of document prose.
    MARKERS: The part of edit markers common to every style.
    EXPERT_SIGNALS_PROTOCOL: The spec plugin's signal wire, whose readers also take the signals part.
  """

  # The removed core markdown protocol.
  OLD = "lazycortex-core:lazy-core.markdown-style"
  # The part of the operator <-> dispatcher channel.
  CALLOUTS = "lazycortex-core:lazy-core.markdown-dispatcher-callouts"
  # The part of the spec experts' signals.
  SIGNALS = "lazycortex-core:lazy-core.markdown-expert-signals"
  # The part of document prose.
  PROSE = "lazycortex-core:lazy-core.markdown-prose"
  # The part of edit markers common to every style.
  MARKERS = "lazycortex-core:lazy-core.markdown-edit-markers"
  # The spec plugin's signal wire, whose readers also take the signals part.
  EXPERT_SIGNALS_PROTOCOL = "lazycortex-specs:lazy-spec.expert-signals-protocol"


# The parts that replace the removed protocol in each known slot; a slot not listed takes `_UNKNOWN_SLOT_PARTS`.
_SLOT_PARTS: dict[str, tuple[str, ...]] = {
  "review.protocols": ( ProtocolRef.CALLOUTS, ProtocolRef.PROSE ),
  "routines.lazy-review.coordinator-watch.protocols": (),
  "routines.lazy-spec.coordinator-watch.protocols": (),
  "routines.lazy-spec.coordinator-deletes.protocols": (),
  "routines.lazy-wiki.scan.protocols": ( ProtocolRef.PROSE, ),
  "routines.lazy-wiki.relink-weekly.protocols": ( ProtocolRef.PROSE, ),
  "routines.lazy-wiki.domain-scan.protocols": ( ProtocolRef.PROSE, ),
  "routines.lazy-wiki.domain-full.protocols": ( ProtocolRef.PROSE, ),
}
# The parts that replace the removed protocol in a slot the table does not know, so its job loses no rule.
_UNKNOWN_SLOT_PARTS = ( ProtocolRef.CALLOUTS, ProtocolRef.SIGNALS, ProtocolRef.PROSE, ProtocolRef.MARKERS )



# ----------------------------------------------------------------------------------------
class MarkdownStyleSplit:
  """
  Replacer of the removed core markdown protocol in a checkout's settings files.

  Every protocol list that still names the removed protocol is rewritten to the parts that replace it, so the jobs
  the list serves lose no rule. A list that names the spec plugin's signal protocol, with or without the removed one,
  also gains the expert-signals part right after that protocol, unless it already names that part. A list that names
  neither stays as it is.

  Attributes:
    repo: Root of the checkout whose settings files are read and rewritten.
  """

  def __init__(self, *, repo: Path) -> None:
    """
    Bind the split to the checkout whose settings files hold the protocol lists.

    Args:
      repo: Root of the checkout.
    """
    # the checkout whose settings files are read and rewritten
    self.repo: Path = repo

  @property
  def files(self) -> tuple[str, ...]:
    """
    Repository-relative paths of the settings files the split covers, the tracked file first.
    """
    return ( SettingsFile.REL, SettingsFile.LOCAL_REL )

  def find_pending(self) -> list[str]:
    """
    Name the protocol lists that still wait for the split, without writing anything.

    Guarantees:
      - Names exactly the lists `run` would change, so an empty answer means `run` writes nothing.

    Returns:
      The slot of each waiting list, tracked file first, in the order the lists stand in each file; empty when no
      list waits.

    Raises:
      ValueError: If a settings file is not valid JSON or its top level is not a JSON object.
      OSError: If a settings file cannot be read.
    """

    # Contract:
    # Names exactly the lists that `run` would change, so an empty answer means `run` writes nothing.

    # the slots that wait, collected file by file
    pending: list[str] = []
    for rel in self.files:
      doc = self._read(self.repo / rel)
      pending.extend(slot for slot, refs in self._list_slots(doc) if self._compute_rewrite(slot, refs) != refs)
    return pending

  def run(self) -> dict[str, list[str]]:
    """
    Rewrite every waiting protocol list in the settings files.

    Guarantees:
      - Nothing is written when any of the settings files cannot be read.
      - A missing local overlay is never created.
      - A file is rewritten only when one of its protocol lists changed.
      - The parts replace the removed protocol at its position; every other entry keeps its order, every other key
        keeps its value and order, and a name already in the list is never added twice.
      - A second run changes nothing.

    Notes:
      - Writes each settings file that holds a waiting list; a file with none is not touched.

    Returns:
      The slots rewritten, keyed by the repository-relative path of the file that was written; empty when nothing
      was written.

    Raises:
      ValueError: If a settings file is not valid JSON or its top level is not a JSON object; nothing is written
        then.
      OSError: If a settings file cannot be read or written.
      RightsWriteError: If a routine's process rewrites a settings file that grants rights.
    """

    # Contract:
    # Nothing is written when any of the two settings files cannot be read.

    # Contract:
    # A missing local overlay is never created.

    # Contract:
    # A file is rewritten only when one of its protocol lists changed.

    # Contract:
    # The parts replace the removed protocol at its position in the list. Every other entry keeps its order, every
    # other key keeps its value and its order, and a name already in the list is never added twice.

    # Contract:
    # A second run changes nothing.

    # every file is read and rewritten in memory before anything is written
    docs = { rel: self._read(self.repo / rel) for rel in self.files }
    changed: dict[str, list[str]] = {}
    for rel, doc in docs.items():
      for slot, refs in self._list_slots(doc):
        new = self._compute_rewrite(slot, refs)
        if new != refs:
          refs[:] = new
          changed.setdefault(rel, []).append(slot)

    # only a file with a changed slot is written
    for rel in changed:
      write_canonical_json(self.repo / rel, docs[rel])
    return changed

  @staticmethod
  def _compute_rewrite(slot: str, refs: list[str]) -> list[str]:
    """
    Compute the references one protocol list holds after the split.

    Args:
      slot: The dotted settings path of the list.
      refs: The protocol references the list holds now; left unchanged.

    Returns:
      The new list: the removed protocol replaced by the parts its slot takes, skipping any the list already names,
      and the signals part placed after the spec plugin's signal wire when the list names that wire.
    """

    # Domain(settings.versioning):
    # # The removed markdown protocol is replaced by the parts its readers need
    # The core markdown protocol is gone, split into an operator-channel part, an expert-signals part, a prose part
    # and an edit-markers part. A protocol list that still names it is rewritten in place: the removed entry gives
    # way to the parts its job needs, at its own position, and every other entry keeps its order.
    # The review default list takes the operator-channel part and the prose part. The three coordinator routines
    # take nothing, because the dispatch code already hands the channel part to every coordinator job, so a listed
    # copy would only repeat it. The four wiki routines take the prose part. Any other list takes all four parts,
    # the channel, the expert signals, the prose and the edit markers, so that no rule it used to read is lost.
    # A list that also carries the spec plugin's signal protocol takes the expert-signals part right after it, so the
    # signal rules stand next to the wire they describe. A part a list already names is never added a second time.

    # the parts the slot takes in place of the removed protocol
    parts =_SLOT_PARTS.get(slot, _UNKNOWN_SLOT_PARTS)
    new: list[str] = []
    for ref in refs:
      if ref == ProtocolRef.OLD:
        new.extend(part for part in parts if part not in refs and part not in new)
      else:
        new.append(ref)

    # a list read by the spec plugin's signal wire also takes the signals part, right after that wire
    if ProtocolRef.EXPERT_SIGNALS_PROTOCOL in new and ProtocolRef.SIGNALS not in new:
      new.insert(new.index(ProtocolRef.EXPERT_SIGNALS_PROTOCOL) + 1, ProtocolRef.SIGNALS)
    return new

  @classmethod
  def _list_slots(cls, node: object, path: str = "") -> Iterator[tuple[str, list[str]]]:
    """
    Walk a settings value and find every protocol list in it.

    Args:
      node: The settings value to walk.
      path: The dotted settings path of `node`; empty for the top level.

    Yields:
      Each protocol list as its slot and the list itself, in document order. The list is the one stored in `node`, so
      changing it in place changes the settings value.
    """
    # an object yields its own protocol list and recurses into every value
    if isinstance(node, dict):
      for key, value in node.items():
        here = f"{path}.{key}" if path else str(key)
        if key == _PROTOCOLS_KEY and isinstance(value, list) and all(isinstance(ref, str) for ref in value):
          yield here, value
        else:
          yield from cls._list_slots(value, here)
      return

    # a list names each element by its class, or by its index when it has none
    if isinstance(node, list):
      for index, item in enumerate(node):
        name = item.get(_CLASS_KEY) if isinstance(item, dict) else None
        yield from cls._list_slots(item, f"{path}[{name if isinstance(name, str) else index}]")

  @staticmethod
  def _read(path: Path) -> dict:
    """
    Parse one settings file as a JSON object, keeping its key order.

    Args:
      path: The settings file; it need not exist.

    Returns:
      The file's top-level object, empty when the file is missing or empty.

    Raises:
      ValueError: If the file is not valid JSON or its top level is not a JSON object.
      OSError: If the file cannot be read.
    """

    # guard: a missing layer records nothing
    if not path.exists():
      return {}

    # the layer's content; an empty file reads as an empty object
    # waiver: stdlib encoding idiom
    doc = json.loads(path.read_text(encoding = "utf-8") or "{}")

    # guard: a layer that is not an object cannot hold protocol lists
    if not isinstance(doc, dict):
      raise ValueError(f"{path}: settings layer is not a JSON object")
    return doc


def cmd_markdown_style_split(argv: list[str]) -> int:
  """
  Run the `markdown-style-split` subcommand: replace the removed markdown protocol in the settings files.

  Without `--check` the waiting protocol lists are rewritten and `{<repo-relative settings file>: [slot, ...]}` is
  printed for each file written, `{}` when nothing was written. With `--check` nothing is written and
  `{"pending": [slot, ...]}` is printed.

  Args:
    argv: Argument vector after the subcommand name (optional `--check` and `--cwd`).

  Returns:
    Process exit code: 0 after a run, or on `--check` while any slot waits; 1 on `--check` when none waits; 2 with
    one line on stderr when a settings file is not valid JSON or not an object — nothing is written then — or when
    a settings file cannot be read or written (`OSError`).

  Raises:
    SystemExit: On an argument error, with exit code 2, raised by the argument parser.
  """
  # the verb's command line: the read-only switch and the repo-root override
  # waiver: argparse CLI signature and help strings, not domain keys
  parser = argparse.ArgumentParser(prog = "lazycortex-core markdown-style-split")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--check", action = "store_true", help = "Only list the protocol lists the split would change")
  # waiver: argparse CLI signature and help strings, not domain keys
  parser.add_argument("--cwd", default = None, help = "Repository root (default: $LAZY_REPO_ROOT or cwd)")
  args = parser.parse_args(argv)
  split = MarkdownStyleSplit(repo = query_repo_root(args.cwd))

  # a check lists the waiting slots and answers by exit code; a run rewrites them
  try:
    if args.check:
      pending = split.find_pending()
      print(json.dumps({ "pending": pending }))
      return 0 if pending else _EXIT_NOTHING
    print(json.dumps(split.run()))
  except (ValueError, OSError) as error:
    print(f"lazycortex-core markdown-style-split: {error}", file = sys.stderr)
    return _EXIT_ERROR
  return 0
