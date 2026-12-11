"""
Logic behind the `lazycortex-specs migrate-defect-choices` verb — brings the open bug proposals of a test report under
review to the catalog-wide bug search and the current choice lines.

An earlier version had the tester search only its own product's bugs and end every defect of a red run with two
choice lines. The search now covers every product of the catalog, a proposal names the product of its bug, and a
`create` carries three choice lines while a `link` or `reopen` carries two. This verb brings every proposal of that
earlier shape still waiting for the operator to the current shape: a `create` whose slug names an existing bug
becomes a `link` or `reopen`, the proposal names its product, and the current lines stand in the report's language.
It never commits.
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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import bug_candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AssetTypeKey, ReleaseKey  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_lockit import Lockit  # noqa: E402


_ENCODING = "utf-8"
_MD_SUFFIX = ".md"
_REPORT_NAME = "test-report.md"
_REVIEW_ACTIVE_KEY = "review_active"
_TRUE = "true"
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# The lines of a report entry and of a proposal callout
_ENTRY_RE = re.compile(r"^#### build\b")
_UPPER_HEADING_RE = re.compile(r"^#{1,3} ")
_PROPOSAL_RE = re.compile(r"^>\s*\[!asset-proposal\]\s*(\w+)\s*$")
_FIELD_RE = re.compile(r"^>\s*([a-z_]+):\s*(.*?)\s*$")
_TASK_RE = re.compile(r"^>\s*- \[( |x|X)\]")
_QUOTE = ">"

# The proposal's forms and fields
_CREATE = "create"
_LINK = "link"
_REOPEN = "reopen"
_CATEGORY = "category"
_PRODUCT = "product"
_SLUG = "slug"
_TARGET = "target"
_BUG = "bug"

# The lockit keys of the choice lines, in their fixed order, per form
CREATE_LINE_KEYS = (
    "defect-choice.create.fix-now", "defect-choice.create.bug-and-fix", "defect-choice.create.bug-later",
)
EXISTING_LINE_KEYS = ( "defect-choice.existing.fix-here", "defect-choice.existing.leave" )

# Result keys
_CHANGED_KEY = "changed"
_SKIPPED_KEY = "skipped"
_PATH_KEY = "path"
_REASON_KEY = "reason"
_REASON_NO_PRODUCT = "no product owns the report"


def _is_release_folder(folder: Path) -> bool:
  """
  Tell whether a folder is a release folder.

  Args:
    folder: The folder to test.

  Returns:
    True when the folder's own note names the release asset type.
  """
  note = folder / f"{folder.name}{_MD_SUFFIX}"
  return note.is_file() and spec_frontmatter.parse(spec_paths.read_text(note))[0].get(
      AssetTypeKey.TYPE) == ReleaseKey.ASSET_TYPE


def _find_newest_entry(lines: list[str]) -> tuple[int, int] | None:
  """
  Find the line span of a report's newest run entry.

  Args:
    lines: The report's lines, endings kept.

  Returns:
    The index of the first `#### build` heading and the index where its entry ends; None when the report has no
    entry.
  """
  fenced = spec_frontmatter.fenced_lines(lines)
  start = next(( i for i, line in enumerate(lines) if not fenced[i] and _ENTRY_RE.match(line) ), None)

  # guard: a report with no run entry has nothing to migrate
  if start is None:
    return None

  # the entry runs to the next run entry or the next heading above it
  for i in range(start + 1, len(lines)):
    if not fenced[i] and ( _ENTRY_RE.match(lines[i]) or _UPPER_HEADING_RE.match(lines[i]) ):
      return start, i
  return start, len(lines)


def _pick_bug(bugs: list[dict], product: str) -> tuple[str, dict] | None:
  """
  Choose the existing bug a proposed slug matches, and the form that follows.

  Args:
    bugs: The catalog's bugs carrying the proposed slug.
    product: The report's own product, preferred among several matches.

  Returns:
    The form `link` or `reopen` and the bug; None when no bug carries the slug.
  """

  # Domain(spec.repair):
  # # A waiting defect is matched against the catalog's bugs by name
  # A defect proposed as a new bug, while a bug of the same name already exists in some product, is that bug: an
  # open one is linked, a released or cancelled one is reopened. Among several, a bug of the report's own product
  # comes first.

  # the report's own product first, then the rest in their stable order
  ordered = sorted(bugs, key = lambda bug: bug[bug_candidates.PRODUCT] != product)
  open_bugs = [ bug for bug in ordered if bug[bug_candidates.STATE] == bug_candidates.STATE_OPEN ]
  if open_bugs:
    return _LINK, open_bugs[0]
  if ordered:
    return _REOPEN, ordered[0]
  return None


def _rewrite_callout(callout: list[str], *, repo: Path, product: str, lang: str) -> list[str] | None:
  """
  Rewrite one proposal callout of the earlier shape, or leave it.

  Args:
    callout: The callout's lines, its head first, endings kept.
    repo: The settings root of the catalog.
    product: The report's own product.
    lang: The report's language.

  Returns:
    The rewritten lines; None when the callout is not a bug proposal of the earlier shape still waiting for a choice.
  """
  form = _PROPOSAL_RE.match(callout[0].rstrip("\r\n"))
  fields = { m.group(1): m.group(2) for line in callout[1:] if (m := _FIELD_RE.match(line.rstrip("\r\n"))) }
  ticks = [ m.group(1) for line in callout[1:] if (m := _TASK_RE.match(line)) ]

  # guard: only a bug proposal not yet migrated, with choice lines and none of them ticked
  if form is None or fields.get(_CATEGORY) != _BUG or _PRODUCT in fields or not ticks or set(ticks) != { " " }:
    return None

  # a create whose slug names an existing bug becomes a link or a reopen of it, under that bug's product
  ending = callout[0][len(callout[0].rstrip("\r\n")):]
  new_form, owner, target = form.group(1), product, None
  if new_form == _CREATE and (picked := _pick_bug(bug_candidates.find_all_bugs(repo, slug = fields.get(_SLUG, "")),
                                                   product)):
    new_form, bug = picked
    owner, target = bug[bug_candidates.PRODUCT], bug[bug_candidates.TARGET]

  # the head, the fields with the product named and the slug turned into a target, then the choice lines
  out = [ f"> [!asset-proposal] {new_form}{ending}" ]
  for line in callout[1:]:
    field = _FIELD_RE.match(line.rstrip("\r\n"))
    if _TASK_RE.match(line):
      continue
    if field and field.group(1) == _SLUG and target is not None:
      out.append(f"> {_TARGET}: {target}{ending}")
      continue
    out.append(line)
    if field and field.group(1) == _CATEGORY:
      out.append(f"> {_PRODUCT}: {owner}{ending}")
  keys = CREATE_LINE_KEYS if new_form == _CREATE else EXISTING_LINE_KEYS
  out.extend(f"> - [ ] {Lockit.text(key, lang)}{ending}" for key in keys)
  return out


def _rewrite_report(text: str, *, repo: Path, product: str, lang: str) -> str | None:
  """
  Rewrite the waiting bug proposals of a report's newest entry.

  Args:
    text: The report's raw text.
    repo: The settings root of the catalog.
    product: The report's own product.
    lang: The report's language.

  Returns:
    The rewritten text; None when nothing in the newest entry changes.
  """
  lines = spec_frontmatter.split_lines(text, keepends = True)
  span = _find_newest_entry(lines)

  # guard: a report with no entry changes nothing
  if span is None:
    return None

  # each callout of the newest entry, rewritten where it is of the earlier shape
  start, end = span
  out = lines[:start]
  changed = False
  i = start
  while i < end:
    if not _PROPOSAL_RE.match(lines[i].rstrip("\r\n")):
      out.append(lines[i])
      i += 1
      continue
    j = i + 1
    while j < end and lines[j].startswith(_QUOTE):
      j += 1
    rewritten = _rewrite_callout(lines[i:j], repo = repo, product = product, lang = lang)
    out.extend(rewritten if rewritten is not None else lines[i:j])
    changed = changed or rewritten is not None
    i = j

  # the rest of the report stays as it is
  return "".join(out + lines[end:]) if changed else None


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Rewrite the waiting bug proposals of every test report under review to the current shape.

  Guarantees:
    - Only the newest run entry of a release's `test-report.md` under review changes, and in it only a bug proposal
      that names no product, carries choice lines and has none ticked.
    - Such a proposal comes out naming its product, turned into a link or reopen of an existing bug of the same name
      anywhere in the catalog, and ending with the current choice lines in the report's language, three under
      create and two under link or reopen.
    - Every other byte stays, a dry run writes nothing, and a second run changes nothing.

  Args:
    repo: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
    dry_run: When True, report what would change and write nothing.

  Returns:
    `{"changed", "skipped"}` — the reports rewritten, as paths relative to the settings root, and the reports left as
    they are for a reason, each a `{"path", "reason"}` record.

  Raises:
    FileNotFoundError: When no settings file lies at or above `repo`.
    OSError: When a report cannot be read or written.
  """

  # Contract:
  # Only the newest run entry of a release's `test-report.md` under review MUST change, and in it only a bug
  # proposal that names no product, carries choice lines and has none ticked. Such a proposal MUST come out naming
  # its product, turned into a link or reopen of an existing bug of the same name anywhere in the catalog, and
  # ending with the current choice lines in the report's language, three under create and two under link or reopen.
  # Every other byte MUST stay, a dry run MUST write nothing, and a second run MUST change nothing.

  # Domain(spec.repair):
  # # A defect still waiting for the operator gets the current choices
  # A red run's defect that the operator has not chosen for yet is brought to the current rules: it is matched
  # against the bugs of every product, names the product whose bug it is, and offers the current choices. A choice
  # the operator already made, and a report already decided, stay as they are.

  # the settings root the result's paths are relative to, and the empty result
  settings_root = spec_paths.require_settings_root(repo)
  result: dict = { _CHANGED_KEY: [], _SKIPPED_KEY: [] }

  # every release's test report under the content root
  for dirpath, dirnames, filenames in os.walk(spec_paths.spec_content_root(settings_root)):
    dirnames.sort()
    folder = Path(dirpath)

    # guard: only a release folder's test report
    if _REPORT_NAME not in filenames or not _is_release_folder(folder):
      continue

    # the report's raw text, its line endings untranslated
    doc = folder / _REPORT_NAME
    with open(doc, encoding = _ENCODING, newline = "") as handle:
      text = handle.read()

    # guard: only a report under review still waits for the operator's choices
    fm_values, _end = spec_frontmatter.parse(text)
    if str(fm_values.get(_REVIEW_ACTIVE_KEY, "")).strip().lower() != _TRUE:
      continue

    # the product the report belongs to; without one there is no product to name
    rel = doc.relative_to(settings_root).as_posix()
    product, _record = resolve_product.effective_record_by_path(settings_root, rel, catalog_guidelines = {})
    if product is None:
      result[_SKIPPED_KEY].append({ _PATH_KEY: rel, _REASON_KEY: _REASON_NO_PRODUCT })
      continue

    # the rewritten report, written unless the run is dry
    lang = note_explainers.lang_for_note(doc)
    new_text = _rewrite_report(text, repo = settings_root, product = product, lang = lang)
    if new_text is None:
      continue
    result[_CHANGED_KEY].append(rel)
    if not dry_run:
      spec_paths.write_text_atomic(doc, new_text, newline = "")

  # both lists in walk order
  return result


def main(argv: list[str]) -> int:
  """
  Run `migrate` from the command line and print its result as JSON.

  Guarantees:
    - With `--check` the verb writes nothing and exits 0 when at least one report would change, 1 when none would.
    - Any failure exits 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: with `--check`, 0 when a report would change and 1 when none would; 0 otherwise; 2 on any failure.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one report would change, 1 when none would;
  # any failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # the verb's three flags
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-defect-choices")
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
    sys.stderr.write(f"migrate-defect-choices: {error!r}\n")
    return _EXIT_FAILED

  # the result as one JSON line; a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  if args.check:
    return _EXIT_OK if result[_CHANGED_KEY] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
