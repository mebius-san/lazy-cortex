"""
Logic behind the `lazycortex-specs migrate-release-close` verb — renames the row that closes a release.

An earlier version labelled that row `Publish`; it is `Close release` now. The verb renames the row in the `# Gates`
of release status notes, keeps its tick, and reports the notes it changed. Where `Close release` already hangs beside
the old row, one row stays, ticked when either was. It never commits.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  pass


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import legacy_gates_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_retest_migrate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_rows  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_keys import GateCheckbox, Section  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The labels of the row that closes a release, the old one and the current one.
_CLOSE_LABELS = frozenset({ legacy_gates_migrate.OLD_CLOSE_LABEL, GateCheckbox.CLOSE_RELEASE })

_H1_PREFIX = "# "
_LF = "\n"
_MD_SUFFIX = ".md"

# The result's wire-shape key, read by the migration step and the tests.
_ROWS_RENAMED_KEY = "rows_renamed"

# The exit code of a failed run, told apart from both `--check` answers.
_EXIT_FAILED = 2


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Rename the `Publish` row to `Close release` in the gates of every release status note.

  Guarantees:
    - On disk only release status notes change, archived releases included, and only those whose `# Gates` holds a
      row labelled `Publish` outside a code fence: the row becomes `Close release` with its tick kept, in a gate
      callout rendered anew with the fixed explanation in the note's language. Where `Close release` already hangs,
      exactly one such row stays, ticked when either was. Every other byte stays, other labels, `# History` and
      every note of another kind included.
    - A dry run writes nothing.
    - A second run over the output of a first run changes nothing.
    - Nothing is committed.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    The report of what changed, or would change in a dry run: `rows_renamed`, the settings-root-relative paths of the
    release notes whose row is renamed, in walk order (sorted directories and files).

  Raises:
    FileNotFoundError: If no settings file exists at or above `repo`.
    ValueError: If the settings file cannot be read as a JSON object, or a note under the content root is not UTF-8
      text.
    OSError: If a note cannot be read or written.
    RuntimeError: If the language of a note whose row is renamed cannot be resolved.
    spec_paths.VaultRootError: If `spec.vault_root` is invalid when the content root is resolved.
  """

  # Contract:
  # On disk only release status notes change, archived releases included: a row labelled `Publish` in `# Gates`
  # outside a code fence becomes `Close release` with its tick kept, in a gate callout rendered anew with the fixed
  # explanation in the note's language. Where `Close release` already hangs, exactly one such row stays, ticked when
  # either was. Every other byte of every file MUST stay.

  # Contract:
  # A dry run MUST write nothing, a second run over the output of a first run MUST change nothing, and nothing is
  # ever committed.

  settings_root = spec_paths.require_settings_root(repo)
  spec_paths.require_valid_settings(settings_root)
  rewrites = _migrate_notes(settings_root)

  # the report names every note whose row is renamed; a dry run stops there
  result = { _ROWS_RENAMED_KEY: [ note.relative_to(settings_root).as_posix() for note, _text in rewrites ] }
  if dry_run:
    return result

  # every changed note is written in place
  for note, text in rewrites:
    spec_paths.write_text_atomic(note, text)
  return result


def _migrate_notes(settings_root: Path) -> list[tuple[Path, str]]:
  """
  Compute the text of every release status note under the spec content root with its `Publish` row renamed.

  Args:
    settings_root: The settings root.

  Returns:
    The release notes whose text changes, each paired with its new text, in walk order (sorted directories and
    files).

  Raises:
    OSError: If a note cannot be read.
    ValueError: If a note is not UTF-8 text, or the settings read for a note's language are unreadable.
    RuntimeError: If the language of a note whose row is renamed cannot be resolved.
    spec_paths.VaultRootError: If the spec content root cannot be resolved.
  """
  rewrites: list[tuple[Path, str]] = []

  # every markdown file under the content root, in a stable order
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    for name in sorted(filenames):

      # guard: only markdown files carry frontmatter
      if not name.endswith(_MD_SUFFIX):
        continue

      # the note's text, read once for the frontmatter check and the rewrite below
      note = Path(dirpath) / name
      text = spec_paths.read_text(note)

      # guard: only a release's status note hangs the row
      if not release_retest_migrate.is_release_note(spec_frontmatter.parse(text)[0]):
        continue

      # a note whose row is renamed is queued for writing
      new_text = _rename_row(note, text)
      if new_text != text:
        rewrites.append(( note, new_text ))
  return rewrites


def _rename_row(note: Path, text: str) -> str:
  """
  Compute a release note's text with the `Publish` row of its gates renamed to `Close release`.

  A `Close release` row already hanging beside it merges with it into one row, ticked when either was.

  Args:
    note: The note's file, which decides the language of the row's explanation.
    text: The note's full text, frontmatter included, with LF line endings.

  Returns:
    The new text, or `text` unchanged when its gates hold no `Publish` row outside a code fence.

  Raises:
    ValueError: If the settings read for the note's language are unreadable.
    RuntimeError: If the note's language cannot be resolved.
  """
  # the body after the frontmatter, split into lines
  _fm_text, end = spec_frontmatter.block(text)
  lines = text[end:].split(_LF)

  # a line inside a code fence is never structure: it opens no section and hangs no row
  prose = [ not fenced for fenced in spec_frontmatter.fenced_lines(lines) ]

  # guard: a note without the gates section hangs no row
  if (head := next(( idx for idx, line in enumerate(lines) if prose[idx] and line.strip() == Section.GATES ),
                   None)) is None:
    return text

  # the section runs to the next H1 outside a fence, or to the end of the note
  stop = next(( idx for idx in range(head + 1, len(lines)) if prose[idx] and lines[idx].startswith(_H1_PREFIX) ),
              len(lines))
  section = lines[head:stop]

  # the closing rows outside a fence, under the old label and the current one
  rows = [ row for row in review_rows.parse_gate_rows(section)
           if prose[head + row.line] and row.label in _CLOSE_LABELS ]

  # guard: a section without a row under the old label stays byte for byte
  if not any(row.label == legacy_gates_migrate.OLD_CLOSE_LABEL for row in rows):
    return text

  # one row under the current label stands for all of them, ticked when any of them was
  row = replace(rows[0], label = GateCheckbox.CLOSE_RELEASE, ticked = any(row.ticked for row in rows))
  callout = review_rows.render_gate_callout(GateCheckbox.CLOSE_VERB, [ row ], note_explainers.lang_for_note(note))

  # the lines around the section are carried over untouched
  return text[:end] + _LF.join([ *lines[:head], *_replace_rows(section, { row.line for row in rows }, callout),
                                 *lines[stop:] ])


def _replace_rows(section: list[str], doomed: set[int], callout: list[str]) -> list[str]:
  """
  Put the new close callout in place of the closing rows of a `# Gates` section.

  A callout that also holds other rows keeps them.

  Args:
    section: The lines of the `# Gates` section.
    doomed: The indexes within `section` of the closing rows to remove.
    callout: The lines of the new close callout.

  Returns:
    The section's lines with the closing rows removed and the new callout standing once, at the place of the first
    callout that held one of them, after that callout when it keeps other rows.
  """
  result: list[str] = []
  pos = 0
  placed = False
  for start, end in review_rows.find_all_gate_spans(section):

    # guard: a callout without a closing row is carried over with the lines around it
    if doomed.isdisjoint(range(start, end)):
      continue
    result.extend(section[pos:start])
    pos = end

    # a callout that also holds other rows loses only the closing row
    rest = [ row for row in review_rows.parse_gate_rows(section[start:end]) if start + row.line not in doomed ]
    if rest:
      result.extend(line for idx, line in enumerate(section[start:end], start) if idx not in doomed)

    # the first callout gives its place to the new one; a later one that is emptied takes the blank line before it
    if not placed:
      result.extend([ *( [ "" ] if rest else [] ), *callout ])
      placed = True
    elif not rest and result and not result[-1].strip():
      result.pop()

  # the lines after the last callout close the section
  return [ *result, *section[pos:] ]


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check`, writes nothing and exits 0 when `rows_renamed` is non-empty, 1 when it is empty.
    - Any failure of the migration exits 2 under every flag and prints no result, never an answer `--check` gives.

  Args:
    argv: Command-line arguments, excluding the program name; `--dry-run` reports without writing, `--check` reports
      without writing and answers through the exit code whether anything is left to migrate, `--cwd` names a
      directory inside the repository (falling back to the `LAZY_REPO_ROOT` environment variable, then the process
      working directory); the run works in the nearest directory at or above it, within its checkout, that holds
      `.claude/lazy.settings.json`, else the checkout's root.

  Returns:
    Exit code: with `--check`, 0 when pending work remains and 1 when none does; 0 otherwise; 2 when the migration
    failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown or malformed.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when `rows_renamed` is non-empty, 1 when it is empty. Any
  # failure of the migration MUST exit 2 under every flag and print no result, so a migration step's `applies_when`
  # predicate never reads a failure as an answer.

  # the verb's flags: two ways to run without writing, and the repository root
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-close")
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
    sys.stderr.write(f"migrate-release-close: {error!r}\n")
    return _EXIT_FAILED
  # a refused content root is a `BaseException` the broad catch above lets through; it fails the run the same way
  except spec_paths.VaultRootError as error:
    sys.stderr.write(f"migrate-release-close: {error!r}\n")
    return _EXIT_FAILED

  # the result goes to stdout for the caller to read
  print(json.dumps(result, ensure_ascii = False))

  # only a check answers through its exit code
  if args.check:
    return 0 if result[_ROWS_RENAMED_KEY] else 1
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
