"""
Logic behind the `lazycortex-specs migrate-note-history` verb — takes the lines nobody needs out of the `# History` of
the asset, product, catalog and release notes.

An earlier release recorded there every coherence check and every fault of the tooling. Neither is an event of the
asset: a check's conflicts are callouts in `# Gates`, and a fault belongs to the error ledger. This verb removes those
lines, in every language they were written in, with the day headings they leave empty. Every other byte stays. It never
commits.
"""
from __future__ import annotations

import argparse
import json
import os
import re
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
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import LEVEL_ROLES, Section, SpecKey, SpecValue  # noqa: E402


# The roles of the notes whose journal is cleaned; an upstream unit and a request carry neither.
_ROLES = frozenset({ SpecValue.ROLE_STATUS, *LEVEL_ROLES })

# The lines of a coherence check, by the wording an earlier release gave them: a finished check with its count, a
# failed one, and one that left neighbours out. The document's name anchors each, so an operator's sentence that
# merely speaks of a check never matches.
_COHERENCE = (
    r"coherence check of \S.*?\.md(?: \(job [^)]*\))?: \d+ conflict\(s\)"
    r"(?:, \d+ neighbour\(s\) dropped over the size budget)?",
    r"coherence check of \S.*?\.md: \d+ neighbour\(s\) dropped over the size budget",
    r"WARNING: coherence check of \S.*?\.md(?: \(job [^)]*\))? delivered no usable result",
    # waiver: the Russian wording an earlier release wrote into notes, matched as data
    r"сверка \S.*?\.md(?: \(job [^)]*\))?: конфликтов — \d+(?:, соседей отброшено по лимиту размера — \d+)?",
    # waiver: the Russian wording an earlier release wrote into notes, matched as data
    r"сверка \S.*?\.md: соседей отброшено по лимиту размера — \d+",
    # waiver: the Russian wording an earlier release wrote into notes, matched as data
    r"WARNING: сверка \S.*?\.md(?: \(job [^)]*\))? не дала пригодного результата",
)

# The warnings about the coordinator's own work: its job died, or it left an approved document at `draft`.
_COORDINATOR = (
    r"WARNING: coordinator job \S+ \(.*?\) died — .*",
    r"WARNING: \S.*?\.md is still at draft after its \S+ review — .*",
    # waiver: the Russian wording an earlier release wrote into notes, matched as data
    r"WARNING: координаторский job \S+ \(.*?\) умер — .*",
    # waiver: the Russian wording an earlier release wrote into notes, matched as data
    r"WARNING: \S.*?\.md всё ещё в draft после ревью \S+ — .*",
)

# The warnings a job was started with. The tools print them in English whatever the note's language; the last wording
# is a coordinator's own retelling of one.
_JOB_INPUT = (
    r"guideline(?: plugin)? not found: .*",
    r"guideline not cut: .*",
    r"guideline manifest unreadable: .*",
    r"`?guidelines-resolve`? unavailable, plugin canon and keys left out: .*",
    r"(?:source request|spec_targets|approved asset|included asset|product folder-note) not found: .*",
    r"(?:coordination|build|test) rules not found: .*",
    r"change list not computed: .*",
    # waiver: the Russian wording a coordinator wrote into notes, matched as data
    r"предупреждение при запуске сборки \d+: .*",
)

# What a removed line looks like, by its kind; the kinds name the counts of the answer.
_REMOVED = {
    "coherence": re.compile("|".join(_COHERENCE)),
    "coordinator": re.compile("|".join(_COORDINATOR)),
    "job-input": re.compile("|".join(_JOB_INPUT)),
}

# A day heading of the journal, the bullet of a line under it, and the prefix of the H1 that ends the section.
_DAY_RE = re.compile(r"#### \d{4}-\d{2}-\d{2}")
_BULLET = "- "
_H1_PREFIX = "# "

_LF = "\n"
_MD_SUFFIX = ".md"

# The result's own wire-shape keys, read by the migration step and the tests.
_CHANGED_KEY = "changed"
_REMOVED_KEY = "removed"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Take the coherence lines and the warnings of the tooling out of the history of every asset and level note.

  Guarantees:
    - A day heading goes only when the lines removed under it were all it had; every other byte keeps its place.
    - An upstream unit, a request, a document and a line outside `# History` are never touched.
    - A dry run writes nothing, and a second run over the result changes nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"changed", "removed"}` — the notes rewritten, as paths relative to the settings root in walk order, and the
    number of lines removed by kind: `coherence`, `coordinator` and `job-input`.

  Raises:
    OSError: When a note cannot be read or written, or no settings file lies at or above `repo`.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # A day heading goes only when the lines removed under it were all it had, and every other byte MUST keep its
  # place. An upstream unit, a request, a document and a line outside `# History` are NEVER touched.

  # Contract:
  # A dry run MUST write no file, and running the verb again over its own output MUST change nothing.

  settings_root = spec_paths.require_settings_root(repo)
  changed: list[str] = []
  removed = dict.fromkeys(_REMOVED, 0)

  # every markdown file below the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):
      # guard: only a markdown file is a note
      if not name.endswith(_MD_SUFFIX):
        continue
      note = Path(dirpath) / name
      try:
        text = spec_paths.read_text(note)
      except UnicodeDecodeError:
        continue

      # guard: only an asset's or a level's own note keeps this journal
      if str(spec_frontmatter.parse(text)[0].get(SpecKey.ROLE, "")).strip() not in _ROLES:
        continue
      new_text, counts = _clean(text)

      # guard: a journal without such a line stays byte-identical
      if not sum(counts.values()):
        continue
      changed.append(note.relative_to(settings_root).as_posix())
      for kind, count in counts.items():
        removed[kind] += count
      if not dry_run:
        spec_paths.write_text_atomic(note, new_text)

  # the notes in walk order, the counts whether or not any line of the kind was met
  return { _CHANGED_KEY: changed, _REMOVED_KEY: removed }


def _clean(text: str) -> tuple[str, dict[str, int]]:
  """
  Take the unwanted lines out of one note's history.

  Args:
    text: The full note text, with LF line endings.

  Returns:
    The note text without the lines and the day headings they left empty, and the number of lines removed by kind.
  """
  counts = dict.fromkeys(_REMOVED, 0)
  _fm_text, end = spec_frontmatter.block(text)
  lines = text[end:].split(_LF)
  fenced = spec_frontmatter.fenced_lines(lines)

  # guard: a note without the section has nothing to clean
  if (head := next(( idx for idx, line in enumerate(lines) if not fenced[idx] and line.rstrip() == Section.HISTORY ),
                   None)) is None:
    return text, counts
  stop = next(
      ( idx for idx in range(head + 1, len(lines)) if not fenced[idx] and lines[idx].startswith(_H1_PREFIX) ),
      len(lines))

  # each unwanted bullet, with the lines that continue it
  gone: set[int] = set()
  for idx in range(head + 1, stop):
    # guard: a quoted line and one that opens no bullet are no event of the journal
    if fenced[idx] or not lines[idx].startswith(_BULLET):
      continue
    entry = lines[idx][len(_BULLET):].strip()
    kind = next(( name for name, pattern in _REMOVED.items() if pattern.fullmatch(entry) ), None)

    # guard: an event of the asset stays
    if kind is None:
      continue
    counts[kind] += 1
    gone.add(idx)
    gone.update(_find_continuation(lines, idx + 1, stop))

  # a day whose every line went goes too, up to the next day or the end of what the section holds
  days = [ idx for idx in range(head + 1, stop) if not fenced[idx] and _DAY_RE.fullmatch(lines[idx].rstrip()) ]
  for number, day in enumerate(days, start = 1):
    after = days[number] if number < len(days) else stop
    held = { idx for idx in range(day + 1, after) if lines[idx].strip() }
    if held and held <= gone:
      gone.add(day)

      # the blank lines of the day go with it, but those before the next section or the end of the note stay
      if after != stop:
        gone.update(range(day, after))
      else:
        gone.update(range(day, max(held) + 1))
        gone.update(_find_blanks_before(lines, day, head, gone))
  return text[:end] + _LF.join(line for idx, line in enumerate(lines) if idx not in gone), counts


def _find_continuation(lines: list[str], start: int, stop: int) -> list[int]:
  """
  Find the lines that continue a bullet.

  Args:
    lines: The body lines.
    start: The line after the bullet.
    stop: The line after the section's last one.

  Returns:
    The indices of the indented lines that follow the bullet without a break.
  """
  found: list[int] = []
  for idx in range(start, stop):
    # guard: a blank line and a line at the margin end the bullet
    if not lines[idx].strip() or not lines[idx][0].isspace():
      break
    found.append(idx)
  return found


def _find_blanks_before(lines: list[str], day: int, head: int, gone: set[int]) -> list[int]:
  """
  Find the blank lines that separated a removed last day from what stays above it.

  Args:
    lines: The body lines.
    day: The line of the removed day's heading.
    head: The line of the section's heading.
    gone: The lines removed so far.

  Returns:
    The indices of the blank lines right above the day, the removed days between them passed over; empty when the
    day follows the section's heading at once.
  """
  found: list[int] = []
  for idx in range(day - 1, head, -1):
    # guard: a line that stays ends the gap
    if idx not in gone and lines[idx].strip():
      break
    found.append(idx)
  return found


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when at least one note would change, 1 when none would.
    - Any failure exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when a note would change and 1 when none would; 0 otherwise; 2 on any failure.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed; also told apart from both `--check` answers.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one note would change, 1 when none would; any
  # failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-note-history")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-note-history: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result))

  # only a check answers through its exit code
  if args.check:
    return 0 if result[_CHANGED_KEY] else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
