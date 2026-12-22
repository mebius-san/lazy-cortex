#!/usr/bin/env python3

"""
Icon-map merge for the lazycortex-obsidian plugin.

Backs the `icon-map-merge` verb, which `lazy-obsidian.iconize-install` calls when an authored icon-map on the current
schema differs from the shipped template. The merge is three-way against a snapshot of the template the map was last
merged from: a change only the template made is taken, a change only the operator made is kept, and a change both
made differently is a conflict the caller resolves per key path.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


# the module's own directory comes first on the import path, so its flat `bin/` siblings resolve by bare name
_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from icon_keys import MapKey  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from obsidian_json_canon import render_canonical_json  # noqa: E402


# The top-level array merged by entry id, and the entry key that identifies a matcher.
_MATCHERS_KEY = "matchers"
_ID_KEY = "id"

# The two answers a conflict takes.
KEEP_AUTHORED = "keep-authored"
TAKE_SHIPPED = "take-shipped"
_CHOICES = ( KEEP_AUTHORED, TAKE_SHIPPED )

# The separator of a `--resolve` value and of a key path's segments.
_RESOLVE_SEP = "="
_PATH_SEP = "."

# The answer's wire-shape keys and states.
_STATE_KEY = "state"
_ADDED_KEY = "added"
_CONFLICTS_KEY = "conflicts"
_KEPT_KEY = "kept_authored"
_TOOK_KEY = "took_shipped"
_PATH_KEY = "path"
_AUTHORED_KEY = "authored"
_SHIPPED_KEY = "shipped"
_STATE_UNCHANGED = "unchanged"
_STATE_MERGED = "merged"
_STATE_CONFLICTS = "conflicts"

# The file encoding the maps are read and written in.
_ENCODING = "utf-8"

# Exit codes of an unresolved conflict and of a refused input.
_EXIT_CONFLICTS = 1
_EXIT_REFUSED = 2


# ----------------------------------------------------------------------------------------
class _Absent:
  """
  Marker type of a key one side does not carry; a copy of the marker is the marker itself.
  """

  def __deepcopy__(self, memo: dict) -> _Absent:
    """
    Return the marker itself, so an absent side stays recognisable after a copy.

    Args:
      memo: The copy memo, unused.

    Returns:
      The marker itself.
    """
    return self


# The marker of a key one side does not carry, told apart from a JSON null.
ABSENT = _Absent()


# ----------------------------------------------------------------------------------------
@dataclass
class MergeRecord:
  """
  Outcome of one icon-map merge.

  Attributes:
    resolutions: The answer chosen per conflicting key path.
    added: Key paths the shipped template added, in merge order.
    conflicts: Every conflict with no answer, as path, authored value and shipped value.
    kept_authored: Count of conflicts answered with the authored value.
    took_shipped: Count of conflicts answered with the shipped value.
  """

  # The answer the caller chose for each conflicting key path
  resolutions: dict[str, str]
  # Key paths the template added, in merge order
  added: list[str] = field(default_factory = list)
  # Conflicts still without an answer
  conflicts: list[dict] = field(default_factory = list)
  # Conflicts answered with the authored value
  kept_authored: int = 0
  # Conflicts answered with the shipped value
  took_shipped: int = 0


def _join(path: str, key: str) -> str:
  """
  Extend a key path by one key.

  Args:
    path: The parent key path, empty at the top level.
    key: The key to append.

  Returns:
    The child key path.
  """
  return f"{path}{_PATH_SEP}{key}" if path else key


def _matcher_path(matcher_id: str) -> str:
  """
  Name one matcher entry as a key path.

  Args:
    matcher_id: The matcher's id.

  Returns:
    The key path of the matcher entry.
  """
  return f"{_MATCHERS_KEY}[{matcher_id}]"


def _resolve_conflict(authored: object, shipped: object, path: str, report: MergeRecord) -> object:
  """
  Pick the value a conflicting key keeps, or record the conflict when it has no answer.

  Args:
    authored: The authored value, or `ABSENT` when the operator removed the key.
    shipped: The shipped value, or `ABSENT` when the template removed the key.
    path: The key path both values sit under.
    report: The merge report collecting answers and open conflicts.

  Returns:
    The chosen value, `ABSENT` when the chosen side has no key; the authored side while the conflict stays open.
  """
  choice = report.resolutions.get(path)

  # an answered conflict takes the side the caller chose
  if choice == TAKE_SHIPPED:
    report.took_shipped += 1
    return copy.deepcopy(shipped)
  if choice == KEEP_AUTHORED:
    report.kept_authored += 1
    return copy.deepcopy(authored)

  # an unanswered conflict is reported, an absent side as null, and keeps the authored side meanwhile
  report.conflicts.append({ _PATH_KEY: path, _AUTHORED_KEY: None if authored is ABSENT else authored,
                            _SHIPPED_KEY: None if shipped is ABSENT else shipped })
  return copy.deepcopy(authored)


# waiver: `object` stands for a JSON value of any shape or the absent marker; no narrower type covers both
def _merge_present(authored: object,
                   shipped: object,
                   base: object,
                   *,
                   path: str,
                   report: MergeRecord) -> object:
  """
  Merge one value both the authored map and the template carry under the same key path.

  Args:
    authored: The authored value.
    shipped: The shipped value.
    base: The value the snapshot carries there, or `ABSENT` when the snapshot has no such key.
    path: The key path the values sit under.
    report: The merge report.

  Returns:
    The merged value.
  """
  # the paint-roots list is the operator's: an authored value stays as it is and never conflicts
  if path == MapKey.PAINT_ROOTS:
    return copy.deepcopy(authored)

  # two objects merge key by key, and the matcher list merges entry by entry, against the snapshot's counterpart
  if isinstance(authored, dict) and isinstance(shipped, dict):
    return merge_objects(authored, shipped, path, report, base = base if isinstance(base, dict) else {})
  if path == _MATCHERS_KEY and isinstance(authored, list) and isinstance(shipped, list):
    return _merge_matchers(authored, shipped, report, base = base if isinstance(base, list) else [])

  # equal values need no answer
  if authored == shipped:
    return copy.deepcopy(authored)

  # a side equal to the snapshot gave way to the side that changed
  if base is not ABSENT and authored == base:
    return copy.deepcopy(shipped)
  if base is not ABSENT and shipped == base:
    return copy.deepcopy(authored)

  # both sides changed the value: a question
  return _resolve_conflict(authored, shipped, path, report)


# waiver: `object` stands for a JSON value of any shape or the absent marker; no narrower type covers both
def _merge_one_sided(authored: object,
                     shipped: object,
                     base: object,
                     *,
                     path: str,
                     report: MergeRecord) -> object:
  """
  Settle a key only one of the authored map and the template carries.

  Args:
    authored: The authored value, or `ABSENT`.
    shipped: The shipped value, or `ABSENT`.
    base: The snapshot's value there, or `ABSENT` when the snapshot has no such key.
    path: The key path.
    report: The merge report.

  Returns:
    The merged value, or `ABSENT` when the key leaves the result.
  """
  # a key the snapshot lacks is new on the side that carries it, and stays
  if base is ABSENT:
    if shipped is not ABSENT:
      report.added.append(path)
      return copy.deepcopy(shipped)
    return copy.deepcopy(authored)

  # a removal on one side stands when the other side left the value as the snapshot had it
  if (shipped if authored is ABSENT else authored) == base:
    return ABSENT

  # a removal against a change on the other side is a question
  return _resolve_conflict(authored, shipped, path, report)


def _merge_matchers(authored: list, shipped: list, report: MergeRecord, *, base: list) -> list:
  """
  Merge the matcher lists by each entry's id, against the snapshot's matchers.

  Args:
    authored: The authored matcher list.
    shipped: The shipped matcher list.
    report: The merge report.
    base: The snapshot's matcher list, empty when there is no snapshot.

  Returns:
    The authored entries in authored order, each merged with its shipped namesake, then the shipped-only entries;
    an entry only one side removed is dropped, and a removal against a change is left to the conflict answer.
  """
  shipped_by_id = { entry[_ID_KEY]: entry for entry in shipped if isinstance(entry, dict) and _ID_KEY in entry }
  base_by_id = { entry[_ID_KEY]: entry for entry in base if isinstance(entry, dict) and _ID_KEY in entry }
  authored_ids = { entry[_ID_KEY] for entry in authored if isinstance(entry, dict) and _ID_KEY in entry }

  # an authored entry keeps its place: merged with its shipped namesake, or settled against the snapshot without one
  merged: list = []
  for entry in authored:
    # an entry with no id cannot be matched and stays as authored
    if not isinstance(entry, dict) or _ID_KEY not in entry:
      merged.append(copy.deepcopy(entry))
      continue

    # the entry's path and its counterpart in the snapshot
    entry_path = _matcher_path(entry[_ID_KEY])
    base_entry = base_by_id.get(entry[_ID_KEY], ABSENT)

    # a namesake in the template merges key by key; without one the entry is settled against the snapshot
    if entry[_ID_KEY] in shipped_by_id:
      merged.append(merge_objects(entry, shipped_by_id[entry[_ID_KEY]], entry_path, report,
                                  base = base_entry if isinstance(base_entry, dict) else {}))
    elif (kept := _merge_one_sided(entry, ABSENT, base_entry, path = entry_path, report = report)) is not ABSENT:
      merged.append(kept)

  # a shipped entry no authored entry carries is new, or settled against the snapshot when the operator removed it
  for entry in shipped:
    # an entry with no id is appended unless the authored list already holds its equal
    if not isinstance(entry, dict) or _ID_KEY not in entry:
      if entry not in authored:
        merged.append(copy.deepcopy(entry))
      continue

    # guard: an entry the authored list carries was merged above
    if entry[_ID_KEY] in authored_ids:
      continue

    # a new entry is appended; one the operator removed stays out unless the answer brings it back
    added = _merge_one_sided(ABSENT, entry, base_by_id.get(entry[_ID_KEY], ABSENT),
                             path = _matcher_path(entry[_ID_KEY]), report = report)
    if added is not ABSENT:
      merged.append(added)
  return merged


def merge_objects(authored: dict,
                  shipped: dict,
                  path: str,
                  report: MergeRecord,
                  *,
                  base: dict | None = None) -> dict:
  """
  Merge a shipped object into an authored one, key by key, against the snapshot both came from.

  Args:
    authored: The authored object.
    shipped: The shipped object.
    path: The key path of both objects, empty at the top level.
    report: The merge report.
    base: The snapshot's object at this path; None or empty when there is no snapshot, which makes the merge
      two-way.

  Returns:
    A new object: the authored keys in authored order, merged with their shipped namesakes, then the shipped-only
    keys in shipped order. A key removed on either side, or settled as absent by an answered conflict, is left out.
  """

  # Domain(obsidian.icon-map-merge):
  # # Merging a shipped icon map into an authored one
  # The shipped template evolves while the operator's own icon map holds personal choices that must survive an
  # update, so the merge is three-way: the authored map and the current template are both compared with a snapshot
  # of the template the authored map was last merged from. Whatever only one side changed is settled without a
  # question. A value only the template changed takes the template's value; a value only the operator changed stays
  # as authored. A key the template removed and the operator left as it was goes; a key only the template added is
  # added; a key only the authored map carries is kept. A key or matcher the operator removed stays removed while the
  # template left it as the snapshot had it, and is a question when the template changed it, because taking the
  # template's side brings it back. Objects found on both sides merge key by key at every depth.
  # Matchers are identified by their id, never by position: an authored matcher keeps its place and merges with the
  # shipped matcher of the same id, and shipped matchers the authored map lacks are appended after it. Any other
  # list counts as one value, changed whole. Equal values never change anything. Only a key both sides changed is a
  # question, and a removal on one side against a change on the other is such a change: taking the template's side
  # then removes the key. The one exception is the top-level list naming which areas of the vault are open to
  # painting: it belongs to the operator, so when the authored map carries it, it stays exactly as authored, never
  # counts as a question and takes no keep-or-take answer; when the authored map lacks it, the template's list is
  # added like any other missing key. The operator answers each question per key path, keeping the authored value or
  # taking the shipped one. An unanswered question leaves the authored value in place, and nothing is written until
  # every question is answered. A map with no snapshot yet is merged two-way: every key counts as new on the side
  # that carries it, and a key carried by both sides with different values is a question. The merge only reads the
  # snapshot and never writes it: the snapshot is recorded by the installer once the merged map is in place, so a
  # merge whose result never landed leaves the old snapshot and the template's changes are seen again next time.

  # the snapshot at this path; without one every key counts as new on the side that carries it
  ancestor = base or {}

  # every authored key keeps its place: merged when the template carries it too, settled alone otherwise
  merged: dict = {}
  for key, value in authored.items():
    # the key's path and its counterpart in the snapshot
    key_path = _join(path, key)
    base_value = ancestor.get(key, ABSENT)

    # a key both sides carry merges; the operator's paint-roots list stays as authored even when the template stops
    # carrying it; any other authored-only key is settled against the snapshot
    if key in shipped:
      merged[key] = _merge_present(value, shipped[key], base_value, path = key_path, report = report)
    elif key_path == MapKey.PAINT_ROOTS:
      merged[key] = copy.deepcopy(value)
    elif (kept := _merge_one_sided(value, ABSENT, base_value, path = key_path, report = report)) is not ABSENT:
      merged[key] = kept

  # a key only the template carries is added, or settled against the snapshot when the operator removed it
  for key, value in shipped.items():
    # guard: a key the authored map carries was merged above
    if key in authored:
      continue

    # a new key is added; one the operator removed stays out unless the answer brings it back
    added = _merge_one_sided(ABSENT, value, ancestor.get(key, ABSENT), path = _join(path, key), report = report)
    if added is not ABSENT:
      merged[key] = added
  return merged


def read_icon_map(path: Path) -> dict:
  """
  Read one icon-map file.

  Args:
    path: The file to read.

  Returns:
    The parsed object.

  Raises:
    ValueError: If the file cannot be read, is not valid JSON, or is not a JSON object.
  """
  try:
    data = json.loads(path.read_text(encoding = _ENCODING))
  except (OSError, ValueError) as error:
    raise ValueError(f"{path}: {error}") from error

  # guard: an icon-map is an object at its top level
  if not isinstance(data, dict):
    raise ValueError(f"{path}: not a JSON object")
  return data


def parse_resolutions(values: list[str]) -> dict[str, str]:
  """
  Parse the `--resolve <key-path>=<choice>` arguments.

  Args:
    values: The raw argument values.

  Returns:
    The answer per key path.

  Raises:
    ValueError: If a value has no `=`, names an empty key path, or names an unknown choice.
  """
  resolutions: dict[str, str] = {}
  for value in values:
    path, sep, choice = value.rpartition(_RESOLVE_SEP)

    # guard: a resolution names a key path and one of the two answers
    if not sep or not path or choice not in _CHOICES:
      raise ValueError(f"--resolve {value!r}: expected <key-path>={KEEP_AUTHORED}|{TAKE_SHIPPED}")
    resolutions[path] = choice
  return resolutions


def run_merge(authored_path: Path,
              shipped_path: Path,
              out: Path,
              resolutions: dict[str, str],
              *,
              base_path: Path | None = None) -> dict:
  """
  Merge the shipped template into an authored icon-map and write the result when the merge is complete.

  Guarantees:
    - The output file is not written while any conflict is open, nor when the merge changes nothing; it is written
      only for a complete merge that differs from the authored icon-map.
    - An authored value the operator changed relative to the snapshot is never overwritten or removed, except where
      its conflict was answered take-shipped; without a snapshot, every authored value counts as changed.
    - The snapshot file is never written, created or changed by the merge, in any state.

  Notes:
    - Writes the merged icon-map to `out`, creating missing parent directories, only in the `merged` state.

  Args:
    authored_path: The authored icon-map.
    shipped_path: The shipped template.
    out: The file the merged icon-map is written to.
    resolutions: The answer per conflicting key path.
    base_path: The snapshot of the template the authored map was last merged from; None or a missing file makes the
      merge two-way.

  Returns:
    The answer: the `state` (`unchanged`, `merged` or `conflicts`), the added key paths, the open conflicts and the
    count of each kind of answer.

  Raises:
    ValueError: If the authored icon-map, the shipped template or an existing snapshot cannot be read as a JSON
      object.
    OSError: If the output directory cannot be created or the output file cannot be written.
  """

  # Contract:
  # The output file is not written while any conflict is open, and not when the merge changes nothing;
  # it is written only for a complete merge that differs from the authored icon-map.

  # Contract:
  # An authored value the operator changed relative to the snapshot is never overwritten or removed,
  # except where its conflict was answered take-shipped. Without a snapshot, every authored value counts as changed.

  # Contract:
  # The snapshot file is only read: the merge never writes, creates or changes it, in any state.

  # the two sides of the merge, and the report that collects its answers
  authored = read_icon_map(authored_path)
  shipped = read_icon_map(shipped_path)
  report = MergeRecord(resolutions = resolutions)

  # the snapshot of the template the map was last merged from is the common ancestor; without one the merge is
  # two-way
  base = read_icon_map(base_path) if base_path is not None and base_path.is_file() else {}
  merged = merge_objects(authored, shipped, "", report, base = base)

  # an open conflict, or a result equal to the authored file, writes nothing
  if report.conflicts:
    state = _STATE_CONFLICTS
  elif merged == authored:
    state = _STATE_UNCHANGED
  else:
    state = _STATE_MERGED

  # a complete merge that changed the map lands in the output file
  if state == _STATE_MERGED:
    out.parent.mkdir(parents = True, exist_ok = True)
    out.write_text(render_canonical_json(merged, ensure_ascii = False), encoding = _ENCODING)

  # the answer carries everything the caller reports or asks about
  return { _STATE_KEY: state, _ADDED_KEY: report.added, _CONFLICTS_KEY: report.conflicts,
           _KEPT_KEY: report.kept_authored, _TOOK_KEY: report.took_shipped }


def main(argv: list[str]) -> int:
  """
  Run the `icon-map-merge` verb and print its answer as JSON.

  Args:
    argv: Arguments after the subcommand: the authored icon-map, `--shipped`, `--out`, any `--resolve` and the
      optional `--base` snapshot path.

  Returns:
    0 for `unchanged` or `merged`, 1 for `conflicts`, 2 when an input or a `--resolve` value is refused or the
    merged file cannot be written.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-obsidian icon-map-merge")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("authored", type = Path)
  # waiver: argparse CLI signature -- option flag
  parser.add_argument("--shipped", type = Path, required = True)
  # waiver: argparse CLI signature -- option flag
  parser.add_argument("--out", type = Path, required = True)
  # waiver: argparse CLI signature -- repeatable option flag
  parser.add_argument("--resolve", action = "append", default = [])
  # waiver: argparse CLI signature -- option flag
  parser.add_argument("--base", type = Path, default = None)
  args = parser.parse_args(argv)

  # a refused input or answer is reported on stderr and writes nothing
  try:
    answer = run_merge(args.authored, args.shipped, args.out, parse_resolutions(args.resolve),
                       base_path = args.base)
  except (ValueError, OSError) as error:
    sys.stderr.write(f"icon-map-merge: {error}\n")
    return _EXIT_REFUSED
  print(json.dumps(answer, ensure_ascii = False))
  return _EXIT_CONFLICTS if answer[_STATE_KEY] == _STATE_CONFLICTS else 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
