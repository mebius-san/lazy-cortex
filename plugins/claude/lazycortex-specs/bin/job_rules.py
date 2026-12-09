"""
Logic behind the `lazycortex-specs job-rules` and `lazycortex-specs migrate-release-rules` verbs.

`job-rules` answers which documents and notes carry the operator's rules for how a release's build job or test job
works; the coordinator agent names the answer in the job's payload. `migrate-release-rules` brings every product's
releases group note to carry the two rule sections the group-note template now writes.
"""
from __future__ import annotations

import argparse
import json
import os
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
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The JSON keys of the answers
_PATHS, _WARNINGS, _ERROR, _UPDATED = "paths", "warnings", "error", "updated"
# The two kinds of job the rules govern
_KIND_BUILD, _KIND_TEST = "build", "test"
# Per kind: the section heading, its protected tag, the `spec` settings key and the missing-document warning
_HEADINGS = { _KIND_BUILD: "# Build rules", _KIND_TEST: "# Test rules" }
_TAGS = { _KIND_BUILD: "#protected/spec/build-rules", _KIND_TEST: "#protected/spec/test-rules" }
_SETTING_KEYS = { _KIND_BUILD: "build_rules", _KIND_TEST: "test_rules" }
_MISSING_WARNINGS = { _KIND_BUILD: "build rules not found: ", _KIND_TEST: "test rules not found: " }
# The settings section and the product-record keys the verbs read
_SPEC_SECTION, _PRODUCTS_SECTION, _SPEC_PATH_KEY = "spec", "products", "spec_path"
# The heading of the section the rule sections follow in a releases group note
_COORD_RULES_HEADING = "# Coordinator rules"
# The comment line that closes the plugin-owned sections of a group note
_OPERATOR_ZONE_LINE = "<!-- Body below is operator-zone. The plugin owns only the sections above. -->"
# The releases folder and its group note's stem
_RELEASES_DIR = "releases"
# Markdown structure the section reader recognises
_H1_PREFIX, _FENCE, _COMMENT_OPEN, _COMMENT_CLOSE = "# ", "```", "<!--", "-->"
# The exit codes of the migration verb's `--check` answer: work left, nothing left
_CHECK_PENDING, _CHECK_CLEAN = 0, 1
# The exit code of a migration run that failed, under every flag, so a failure never reads as a `--check` answer
_EXIT_FAILED = 2
# The encoding every note is read and written in
_ENCODING = "utf-8"
# The two line ends a note may use
_CRLF, _LF = "\r\n", "\n"
# The file mode a note is rewritten in
_WRITE_MODE = "w"


def _print_error(error: str) -> int:
  """
  Print the `job-rules` error answer.

  Args:
    error: Why no answer can be given.

  Returns:
    The refused exit code, 1.
  """
  # the error answer carries no paths at all, never a partial list
  print(json.dumps({ _PATHS: None, _WARNINGS: [], _ERROR: error }))
  return 1


def _find_all_section_lines(text: str, heading: str) -> list[str] | None:
  """
  Read the body lines of one H1 section of a markdown text.

  Args:
    text: The markdown text.
    heading: The section's heading line.

  Returns:
    The lines between the heading and the next H1 heading outside a code fence, or None when the text has no such
    heading outside a code fence.
  """
  body: list[str] | None = None
  fenced = False
  for line in text.splitlines():

    # a fence opens or closes a code block, in which no heading counts
    if line.lstrip().startswith(_FENCE):
      fenced = not fenced
      if body is not None:
        body.append(line)
      continue

    # a heading outside a fence either opens the section or ends it
    if not fenced and line.startswith(_H1_PREFIX):
      if body is not None:
        return body
      if line.rstrip() == heading:
        body = []
      continue

    # a line inside the section belongs to its body
    if body is not None:
      body.append(line)
  return body


def _read_has_rule_text(path: Path, kind: str) -> bool:
  """
  Tell whether a note's rule section of one kind holds any text.

  Notes:
    - Reads the note from disk.

  Args:
    path: The note.
    kind: The job kind whose section is read.

  Returns:
    True when the section exists and holds a line other than blanks, its protected tag and HTML comments.
  """

  # Domain(spec.dispatch):
  # # A rule section counts only when it holds a rule
  # A note contributes its rules to a release job only when its rule section holds an actual line of text. A
  # section that is empty, carries only its ownership marker, or holds only comments, as a freshly written
  # releases group note does, is no layer at all, so a placeholder never stands in for a rule.

  # guard: a note that cannot be read holds no readable rules
  try:
    text = path.read_text(encoding = _ENCODING)
  except (OSError, ValueError):
    return False

  # guard: no section of this kind in the note
  if (lines := _find_all_section_lines(text, _HEADINGS[kind])) is None:
    return False

  # any text outside HTML comments that is neither blank nor the tag is a rule; a comment may span lines
  in_comment = False
  for line in lines:
    outside, in_comment = _split_comment_text(line, in_comment)
    if outside.strip() not in ( "", _TAGS[kind] ):
      return True
  return False


def _split_comment_text(line: str, in_comment: bool) -> tuple[str, bool]:
  """
  Split one line into its text outside HTML comments and the comment state at its end.

  Args:
    line: The line to split.
    in_comment: Whether a comment opened on an earlier line is still open where the line starts.

  Returns:
    The line's text outside every comment, and whether a comment is still open where the line ends.
  """
  text = ""
  rest = line
  while rest:
    # inside a comment everything up to its close is dropped; a comment that does not close runs on past the line
    if in_comment:
      close = rest.find(_COMMENT_CLOSE)
      in_comment = close < 0
      rest = "" if in_comment else rest[close + len(_COMMENT_CLOSE):]
    # outside a comment the text up to the next comment opening is kept, all of it when no comment opens
    else:
      start = rest.find(_COMMENT_OPEN)
      in_comment = start >= 0
      text += rest[:start] if in_comment else rest
      rest = rest[start + len(_COMMENT_OPEN):] if in_comment else ""

  # the text outside every comment, and whether a comment is still open at the line's end
  return text, in_comment


def _find_all_layer_notes(repo: Path, rel: str) -> list[Path]:
  """
  List the notes whose rule sections bear on a release note, outermost first.

  Notes:
    - Reads the product registry.

  Args:
    repo: The repository root.
    rel: The release note's repo-relative path.

  Returns:
    The level notes of the enclosing products and of the owning product, the container notes from the product
    root down to the release's folder, then the release note itself; a note that does not exist is left out.

  Raises:
    ValueError: If the settings cannot be read, including when they are not a JSON object.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root; unreadable settings raise
      `ValueError` first.
  """
  note = repo / rel
  key, record = resolve_product.effective_record_by_path(repo, rel)
  content_root = spec_paths.spec_content_root(repo)

  # every product record on the chain, outermost first, closing with the owning product's own
  records = [ resolve_product.resolve_product_by_key(repo, ancestor) or {}
              for ancestor in (resolve_product.ancestor_chain(repo, key) if key else []) ]
  records.append(record or {})

  # each product's level note, named after its own folder
  notes: list[Path] = []
  product_dir: Path | None = None
  for product_record in records:
    spec_path = product_record.get(_SPEC_PATH_KEY)
    if isinstance(spec_path, str) and spec_path:
      product_dir = content_root / spec_path
      notes.append(product_dir / f"{product_dir.name}.md")

  # the container notes between the owning product's root and the release's own folder, shallowest first
  if product_dir is not None and product_dir in note.parent.parents:
    containers = [ ancestor for ancestor in note.parent.parents if product_dir in ancestor.parents ]
    notes.extend(container / f"{container.name}.md" for container in reversed(containers))

  # the release note closes the chain, and only notes that exist are layers
  notes.append(note)
  return [ path for path in notes if path.is_file() ]


def main(argv: list[str]) -> int:
  """
  Print the documents and notes that carry the rules of a release's build or test job, as one JSON line.

  Works in the settings root of the checkout the command runs in.

  Guarantees:
    - For a command line that parses and a content root the settings accept, standard output holds exactly one JSON
      line.
    - A successful answer exits 0 and carries the warnings and the paths, outermost layer first: the vault-wide
      document, then each product note, container note and the release note whose rule section of the kind holds
      text.
    - An error answer, exiting 1, carries no paths at all, no warnings and an error message.

  Args:
    argv: Command-line arguments, excluding the program name: the release note, relative to the settings root, and
      `--kind build|test`.

  Returns:
    Exit code: 0 for a successful answer, 1 for an error answer, given when the note is no file, lies outside the
    repository, or the settings cannot be read.

  Raises:
    SystemExit: With code 2 when `--kind` is missing or not `build` / `test`, or `argv` holds an unknown argument;
      nothing is printed to standard output.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root; unreadable settings exit 1
      instead. The CLI entry turns it into a refusal on standard error.
  """

  # Contract:
  # For a command line that parses and an accepted content root, stdout carries exactly one JSON line. Exit 0
  # answers `{"paths", "warnings"}`, the paths outermost layer first: the vault-wide document, then every product
  # note, container note and the release note whose rule section of the kind holds text. Exit 1 answers
  # `{"paths": null, "warnings": [], "error"}`. A usage error exits 2 through argparse with nothing on stdout. The
  # coordinator agent copies `paths` into the job's payload `rules` and journals each warning.

  # Domain(spec.dispatch):
  # # Layer order of a release job's rules
  # The rules for a release's build or test job come in layers, listed from the widest to the narrowest. The
  # vault-wide document comes first. Then come the notes of the products enclosing the owning product, outermost
  # first, and the owning product's own note. Then come the container notes between the owning product's root and
  # the release's folder, shallowest first. The release's own note comes last. A deeper layer wins over a wider one
  # it disagrees with, so a rule written closer to the release overrides a general one. A layer that does not exist
  # is simply absent, and a configured vault-wide document that is missing is reported as a warning, never listed.

  # the note and the job kind from the command line
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs job-rules")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--kind", required = True, choices = ( _KIND_BUILD, _KIND_TEST ))
  args = parser.parse_args(argv)

  # the directory whose settings the answer reads, and the note named relative to it
  repo = spec_locator.query_settings_root()
  note = repo / args.note

  # guard: a note that is no file has no layers to answer for
  if not note.is_file():
    return _print_error(f"note not found: {note}")

  # guard: a note outside the repository belongs to no product of it
  try:
    rel = note.resolve().relative_to(repo.resolve()).as_posix()
  except ValueError:
    return _print_error(f"note outside the repository: {note}")

  # guard: settings that cannot be read leave no layer chain to answer from
  try:
    paths, warnings = read_rule_paths(repo, rel, args.kind)
  except ValueError as error:
    return _print_error(str(error))

  # the answer, one JSON line
  print(json.dumps({ _PATHS: paths, _WARNINGS: warnings }))
  return 0


def read_rule_paths(repo: Path, rel: str, kind: str) -> tuple[list[str], list[str]]:
  """
  List the documents and notes that carry the rules of a release's build or test job.

  Guarantees:
    - The paths come outermost layer first: the vault-wide document, then each product note, container note and the
      release note whose rule section of the kind holds text.
    - A configured vault-wide document that is no file is named in the warnings and never listed.

  Args:
    repo: The settings root the paths are relative to.
    rel: The release note's path relative to the settings root.
    kind: The job kind, `build` or `test`.

  Returns:
    A `(paths, warnings)` pair: the paths relative to the settings root, and one warning per configured document
    that is missing.

  Raises:
    ValueError: If the settings cannot be read, including when they are not a JSON object.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root.
  """

  # Contract:
  # The paths come outermost layer first: the vault-wide document, then every product note, container note and the
  # release note whose rule section of the kind holds text. A configured vault-wide document that is no file is one
  # warning and never a path.

  layer_notes = _find_all_layer_notes(repo, rel)

  # the vault-wide document first; a configured path that is no file is a warning, never a path
  paths: list[str] = []
  warnings: list[str] = []
  doc_rel = (gate_dispatch.load_settings(repo).get(_SPEC_SECTION) or {}).get(_SETTING_KEYS[kind])
  if isinstance(doc_rel, str) and doc_rel:
    if (repo / doc_rel).is_file():
      paths.append(doc_rel)
    else:
      warnings.append(f"{_MISSING_WARNINGS[kind]}{doc_rel}")

  # then every note whose rule section of this kind holds text
  paths.extend(path.relative_to(repo).as_posix() for path in layer_notes if _read_has_rule_text(path, kind))
  return paths, warnings


def _insert_rule_sections(text: str) -> str:
  """
  Add the rule sections a releases group note lacks.

  Args:
    text: The group note's text.

  Returns:
    The text with each missing rule section inserted, the build section before the test section: a lone missing test
    section right after the build section, otherwise right after the end of the coordinator rules section (before
    the operator-zone comment when that section has one), else right before the operator-zone comment, else at the
    end; the text unchanged when both sections are present.

  Raises:
    ValueError: If a code fence opened before the insertion point is never closed.
  """

  # Domain(spec.notes):
  # # Place of the rule sections in a releases group note
  # A releases group note carries a build rules section and a test rules section among the sections the plugin
  # owns, directly after the coordinator rules section and above the operator zone. The build section always
  # precedes the test section. A section the note already has is kept where it stands, and only the missing one is
  # added, so an operator's edits to existing rules are never moved or rewritten. A note with no coordinator rules
  # section takes the new sections at the edge of the operator zone, still inside the plugin-owned part.

  # the rule sections the note does not carry yet
  missing = [ kind for kind in ( _KIND_BUILD, _KIND_TEST )
              if _find_all_section_lines(text, _HEADINGS[kind]) is None ]

  # guard: both sections already present
  if not missing:
    return text

  # the line the insertion goes before, outside every code fence: the end of the build section when only the test
  # section is missing, else the end of the coordinator section, else the operator-zone comment, else the end of
  # the file
  lines = text.splitlines(keepends = True)
  unfenced = _find_all_unfenced_positions(lines)
  after = _HEADINGS[_KIND_BUILD] if missing == [ _KIND_TEST ] else _COORD_RULES_HEADING
  index = _find_section_end(lines, unfenced, after)
  if index is None:
    index = next(( pos for pos in unfenced if lines[pos].strip() == _OPERATOR_ZONE_LINE ), len(lines))

  # guard: a code fence left open runs to the end of the note, so a block placed after its opening would be code
  if (fence := _find_unclosed_fence(lines)) is not None and index > fence:
    raise ValueError(f"code fence opened on line {fence + 1} is never closed; the rule sections have no place "
                     "outside it")

  # each missing section as its heading, its tag and a blank line, in build-then-test order, in the note's own
  # line ends
  eol = _CRLF if _CRLF in text else _LF
  block = "".join(f"{_HEADINGS[kind]}{eol}{_TAGS[kind]}{eol}{eol}" for kind in missing)

  # the text before the insertion point, closed by a line end so the block starts a line of its own
  head = "".join(lines[:index])
  # guard: a last line with no line end would otherwise run into the inserted heading
  if head and not head.endswith(_LF):
    head += eol

  # the block spliced in between the two halves
  return head + block + "".join(lines[index:])


def _find_all_unfenced_positions(lines: list[str]) -> list[int]:
  """
  List the lines of a note that lie outside every code fence.

  Args:
    lines: The note's lines.

  Returns:
    The indexes of the lines that are neither inside a code fence nor a fence line, in order.
  """
  positions: list[int] = []
  fenced = False
  for pos, line in enumerate(lines):

    # a fence line opens or closes a code block and is itself no boundary
    if line.strip().startswith(_FENCE):
      fenced = not fenced

    # a line outside every fence may open or end a section
    elif not fenced:
      positions.append(pos)
  return positions


def _find_unclosed_fence(lines: list[str]) -> int | None:
  """
  Find the code fence of a note that is opened and never closed.

  Args:
    lines: The note's lines.

  Returns:
    The index of the fence line that opens a code block no later fence line closes, or None when every fence is
    closed.
  """
  fences = [ pos for pos, line in enumerate(lines) if line.strip().startswith(_FENCE) ]

  # an odd count of fence lines leaves the last one open
  return fences[-1] if len(fences) % 2 else None


def _find_section_end(lines: list[str], unfenced: list[int], heading: str) -> int | None:
  """
  Find where one H1 section of a group note ends.

  Args:
    lines: The note's lines, with their line ends.
    unfenced: The indexes of the lines outside every code fence, in order.
    heading: The section's heading line.

  Returns:
    The index of the first line after the section — the next H1 heading or the operator-zone comment outside a
    code fence, whichever comes first, else the end of the lines — or None when no line outside a code fence is
    the heading. Trailing whitespace on a line is ignored when it is compared with the heading.
  """
  # only a line outside every code fence opens the section, its trailing whitespace ignored as the section reader
  # ignores it
  start = next(( pos for pos in unfenced if lines[pos].rstrip() == heading ), None)

  # guard: no such section outside a code fence
  if start is None:
    return None

  # the section runs to the next heading or the operator-zone comment outside a code fence
  return next(( pos for pos in unfenced if pos > start
                and (lines[pos].startswith(_H1_PREFIX) or lines[pos].strip() == _OPERATOR_ZONE_LINE) ), len(lines))


def _find_all_group_notes(repo: Path) -> list[Path]:
  """
  List the releases group notes of every registered product.

  Notes:
    - Reads the product registry and checks the notes on disk.

  Args:
    repo: The repository root.

  Returns:
    Each product's `releases/releases.md` that exists, in product-key order.

  Raises:
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root, or when the settings file
      exists but cannot be read as a JSON object.
  """
  content_root = spec_paths.spec_content_root(repo)

  # the group note of each product's releases folder
  notes: list[Path] = []
  for _key, record in sorted((gate_dispatch.load_settings(repo).get(_PRODUCTS_SECTION) or {}).items()):
    spec_path = record.get(_SPEC_PATH_KEY) if isinstance(record, dict) else None
    if isinstance(spec_path, str) and spec_path:
      group_note = content_root / spec_path / _RELEASES_DIR / f"{_RELEASES_DIR}.md"
      if group_note.is_file():
        notes.append(group_note)
  return notes


def _read_all_pending_rewrites(repo: Path) -> list[tuple[Path, str]]:
  """
  List the releases group notes of a repository that lack a rule section, each with the text it should hold.

  Notes:
    - Reads the notes on disk and writes nothing.

  Args:
    repo: The settings root.

  Returns:
    Each note that lacks a section, in product-key order, paired with its text with the missing sections inserted.

  Raises:
    OSError: If a note cannot be read.
    ValueError: If a note is not UTF-8 text, or holds a code fence left open before the place the sections go; the
      message names the note.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root, or when the settings file
      exists but cannot be read as a JSON object.
  """
  pending: list[tuple[Path, str]] = []
  for note in _find_all_group_notes(repo):

    # read without newline translation, so every line end stays as the note has it; a refusal names the note
    try:
      with note.open(encoding = _ENCODING, newline = "") as handle:
        text = handle.read()
      new_text = _insert_rule_sections(text)
    except ValueError as error:
      raise ValueError(f"{note}: {error}") from error

    # a note whose text changes lacks a section
    if new_text != text:
      pending.append(( note, new_text ))
  return pending


def _save_note(note: Path, text: str) -> None:
  """
  Rewrite a note with the given text, its line ends kept as given.

  Args:
    note: The note.
    text: The note's new text.

  Raises:
    OSError: If the note cannot be written.
  """
  # written without newline translation, so the line ends stay as the text has them
  with note.open(_WRITE_MODE, encoding = _ENCODING, newline = "") as handle:
    handle.write(text)


def main_migrate(argv: list[str]) -> int:
  """
  Add the build and test rule sections to every product's releases group note that lacks them.

  Guarantees:
    - Only the missing sections are inserted; every other byte of a note stays, and the verb never commits.
    - With `--check`, writes nothing and exits 0 when at least one note would change, 1 when none would.
    - Any failure exits 2 under every flag, never the `--check` answer "nothing to do"; the one exception is a
      `VaultRootError` refusal of the content root, which leaves the function as an exception that the CLI entry
      maps to exit 2.
    - Every note is read and checked before any note is written, so a note that cannot be read, is not UTF-8 text,
      or holds a code fence left open before the place the sections go refuses the run with every note untouched.

  Notes:
    - On success standard output holds one JSON line naming the repo-relative notes the run changed or, with
      `--check`, would change.
    - A note that cannot be written stops the run with nothing printed to standard output, the notes before it
      already rewritten.

  Args:
    argv: Command-line arguments, excluding the program name; `--check` reports without writing, `--cwd` names a
      directory inside the repository to work in.

  Returns:
    Exit code: with `--check`, 0 when work is left and 1 when none is; 0 otherwise; 2 when the run failed.

  Raises:
    SystemExit: With code 2, when an argument is unknown.
    VaultRootError: When `spec.vault_root` names no sub-directory of the settings root, or when the settings file
      exists but cannot be read as a JSON object; it is not caught here, and the CLI entry turns it into exit 2
      with its message on standard error.
  """

  # Contract:
  # The verb inserts only the missing rule sections and keeps every other byte; it never commits. With `--check`
  # it writes nothing and exits 0 when at least one note would change, 1 when none would; the migration step's
  # `applies_when` predicate builds on this answer.

  # Contract:
  # Any failure exits 2 under every flag, so a failure is never mistaken for the `--check` answer "nothing to do".
  # The one exception at this level is a `VaultRootError` refusal of the content root, which leaves the function
  # as an exception; the CLI entry maps it to exit 2 with its message on stderr.

  # Contract:
  # Every note is read and checked before any note is written, so a note that cannot be read, is not UTF-8 text, or
  # holds a code fence left open above the place the sections go refuses the run with every note untouched. The
  # migration step's `## Done when` builds on this to tell the operator a re-run is safe.

  # the flags from the command line
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-release-rules")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the notes of the directory whose settings name the products, rewritten unless only checking; any failure
  # exits 2 under every flag
  try:
    repo = spec_locator.query_settings_root(args.cwd)
    pending = _read_all_pending_rewrites(repo)
    if not args.check:
      for note, text in pending:
        _save_note(note, text)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-release-rules: {error}\n")
    return _EXIT_FAILED

  # the notes changed, or with `--check` the notes that would change
  print(json.dumps({ _UPDATED: [ os.path.relpath(note, repo).replace(os.sep, "/") for note, _text in pending ] }))

  # the check answers through the exit code whether anything is left
  if args.check:
    return _CHECK_PENDING if pending else _CHECK_CLEAN
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
