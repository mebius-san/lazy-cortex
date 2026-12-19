"""
Logic behind the `lazycortex-specs migrate-defect-links` verb — gives every bug proposal of a test report under review
that names an existing bug a clickable link to that bug.

A defect of a red run that names an existing bug carries the bug's folder in a `target` field, a bare path the reader
cannot open. The tester now writes a `link` field beside it, a wikilink to the bug's note. This verb adds that field
to every such proposal written before the change, in every run entry of a report still under review. It never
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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import bug_candidates  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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


_ENCODING = "utf-8"
_MD_SUFFIX = ".md"
_REPORT_NAME = "test-report.md"
_REVIEW_ACTIVE_KEY = "review_active"
_TRUE = "true"
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2

# The lines of a proposal callout
_PROPOSAL_RE = re.compile(r"^>\s*\[!asset-proposal\]\s*(\w+)\s*$")
_FIELD_RE = re.compile(r"^>\s*([a-z_]+):\s*(.*?)\s*$")
_QUOTE = ">"
_EOL = "\r\n"
_LF = "\n"

# The proposal's forms and fields
_EXISTING_FORMS = frozenset({ "link", "reopen" })
_CATEGORY = "category"
_PRODUCT = "product"
_TARGET = "target"
_LINK = "link"
_BUG = "bug"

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


def _find_link(repo: Path, *, product: str, target: str) -> str | None:
  """
  Find the wikilink of the bug a proposal names.

  Args:
    repo: The settings root of the catalog.
    product: The key of the product that owns the bug.
    target: The bug's folder relative to that product's root.

  Returns:
    The bug's wikilink; None when the catalog holds no such bug.
  """
  bugs = bug_candidates.find_all_bugs(repo, slug = Path(target).name)
  return next(( bug[bug_candidates.LINK] for bug in bugs
                if bug[bug_candidates.PRODUCT] == product and bug[bug_candidates.TARGET] == target ), None)


def _rewrite_callout(callout: list[str], *, repo: Path, product: str | None) -> list[str] | None:
  """
  Add the bug's link to one proposal callout, or leave it.

  Args:
    callout: The callout's lines, its head first, endings kept.
    repo: The settings root of the catalog.
    product: The report's own product; None when no product owns the report.

  Returns:
    The callout with the link line after its target; None when the callout is no bug proposal of an existing bug
    still without a link, or the catalog holds no such bug.
  """
  form = _PROPOSAL_RE.match(callout[0].rstrip(_EOL))
  fields = { m.group(1): m.group(2) for line in callout[1:] if (m := _FIELD_RE.match(line.rstrip(_EOL))) }
  owner = fields.get(_PRODUCT) or product

  # guard: only a bug link or reopen naming its target and owner, still without a link
  if (form is None or form.group(1) not in _EXISTING_FORMS or fields.get(_CATEGORY) != _BUG
      or _LINK in fields or not fields.get(_TARGET) or owner is None):
    return None

  # guard: a proposal whose bug the catalog no longer holds stays as it is
  link = _find_link(repo, product = owner, target = fields[_TARGET])
  if link is None:
    return None

  # the link line follows the target line with that line's ending; a target ending the file gains one first
  out: list[str] = []
  for line in callout:
    body = line.rstrip(_EOL)
    field = _FIELD_RE.match(body)
    if not ( field and field.group(1) == _TARGET ):
      out.append(line)
      continue
    ending = line[len(body):]
    out.extend([ f"{body}{ending or _LF}", f"> {_LINK}: {link}{ending}" ])
  return out


def _rewrite_report(text: str, *, repo: Path, product: str | None) -> str | None:
  """
  Add the bug links to every waiting proposal of a report.

  Args:
    text: The report's raw text.
    repo: The settings root of the catalog.
    product: The report's own product; None when no product owns the report.

  Returns:
    The rewritten text; None when nothing changes.
  """
  lines = spec_frontmatter.split_lines(text, keepends = True)
  fenced = spec_frontmatter.fenced_lines(lines)

  # each callout outside a fence, rewritten where it lacks its link
  out: list[str] = []
  changed = False
  i = 0
  while i < len(lines):
    if fenced[i] or not _PROPOSAL_RE.match(lines[i].rstrip(_EOL)):
      out.append(lines[i])
      i += 1
      continue
    j = i + 1
    while (j < len(lines) and not fenced[j] and lines[j].startswith(_QUOTE)
           and not _PROPOSAL_RE.match(lines[j].rstrip(_EOL))):
      j += 1
    rewritten = _rewrite_callout(lines[i:j], repo = repo, product = product)
    out.extend(rewritten if rewritten is not None else lines[i:j])
    changed = changed or rewritten is not None
    i = j

  # the whole text, or nothing when no callout changed
  return "".join(out) if changed else None


def migrate(repo: Path, *, dry_run: bool = False) -> dict:
  """
  Add the bug links to the waiting bug proposals of every test report under review.

  Guarantees:
    - Only a release's `test-report.md` under review changes, and in it only a bug `link` or `reopen` proposal
      outside a fence that names its target and carries no `link` field, when the catalog holds the bug it names.
    - Such a proposal gains one `link` line with the bug's wikilink right after its target line.
    - Choice lines and every other byte stay, a dry run writes nothing, and a second run changes nothing.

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
  # Only a release's `test-report.md` under review MUST change, and in it only a bug `link` or `reopen` proposal
  # outside a fence that names its target and carries no `link` field, when the catalog holds the bug it names:
  # one `link` line with the bug's wikilink MUST follow the target line. Choice lines and every other byte MUST
  # stay, a dry run MUST write nothing, and a second run MUST change nothing.

  # Domain(spec.repair):
  # # A defect that names a known bug opens it in one click
  # A red run's defect that names an existing bug carries a link to that bug's note, so the operator choosing what
  # to do with the defect can open the bug straight from the report. A defect written before the link existed gets
  # it, in every run of a report still waiting for the operator; the operator's choices stay as they are.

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

    # the rewritten report, written unless the run is dry
    rel = doc.relative_to(settings_root).as_posix()
    product, _record = resolve_product.effective_record_by_path(settings_root, rel, catalog_guidelines = {})
    new_text = _rewrite_report(text, repo = settings_root, product = product)
    if new_text is None:
      if product is None:
        result[_SKIPPED_KEY].append({ _PATH_KEY: rel, _REASON_KEY: _REASON_NO_PRODUCT })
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
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-defect-links")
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
    sys.stderr.write(f"migrate-defect-links: {error!r}\n")
    return _EXIT_FAILED

  # the result as one JSON line; a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  if args.check:
    return _EXIT_OK if result[_CHANGED_KEY] else _EXIT_NOTHING
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
