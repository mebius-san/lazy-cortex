"""
Size limit of a spec document: how large one file may grow, how large it is, and whether an excess is accepted.

A document's type declares its limit and the basis it is split on; a product may set a limit of its own, never above
the ceiling common to all documents. The journals a review keeps in the document are not counted. A document that is never split may carry an accepted excess in its
`size-waiver` frontmatter key.
"""
from __future__ import annotations

from typing import NamedTuple

import argparse
import json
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
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_doc_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_doc_types import DocSplit, DocTypeFlag  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import Section  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_KB = 1024
_MD_SUFFIX = ".md"

# The asset type whose description is short and never split, the document type it is written in, and its limit.
_CHANGE = "change"
_CHANGE_DOC_TYPE = "design"
_CHANGE_MAX_KB = 40

# The sections a review keeps its journals in, each with the tag that tells it from a section of the same name.
_JOURNALS = {
    Section.HISTORY: doc_paths.HISTORY_TAG,
    doc_paths.REVIEW_LOG: "#protected/review/log",
}

# An H1 heading, the only heading level that bounds a protected section.
_H1_RE = re.compile(r"# \S")

# The frontmatter key of an accepted excess and its two fields.
_WAIVER_KEY = "size-waiver"
_WAIVER_REASON = "reason"
_WAIVER_MAX_BYTES = "max_bytes"
_WHOLE_NUMBER_RE = re.compile(r"[0-9]+")

_OUT_IS_OVER = "is_over"
_OUT_PATH = "path"

_FENCE = "---"
# How much above the size at hand a new waiver accepts, in percent.
_WAIVER_ROOM = 5
_PERCENT = 100


# ----------------------------------------------------------------------------------------
class SizeRecord(NamedTuple):
  """
  The measured size of one document against its limit.

  Attributes:
    size: The counted size in bytes.
    limit: The limit in bytes, or None when the document has none.
    split: The basis the document is split on, one of the `DocSplit` values.
    waived: Whether a valid waiver covers the size.
    waiver_error: What is wrong with the document's waiver, or None.
  """

  # The counted size in bytes.
  size: int
  # The limit in bytes, or None when the document has none.
  limit: int | None
  # The basis the document is split on, one of the `DocSplit` values.
  split: str
  # Whether a valid waiver covers the size.
  waived: bool
  # What is wrong with the document's waiver, or None.
  waiver_error: str | None

  @property
  def is_over(self) -> bool:
    """
    Whether the size is above the limit, a waiver notwithstanding; never true for a document without a limit.
    """
    return self.limit is not None and self.size > self.limit


# ----------------------------------------------------------------------------------------
class OverRecord(NamedTuple):
  """
  One file above its limit.

  Attributes:
    path: The file.
    size: Its counted size in bytes.
    limit: The bar it crossed in bytes: the limit, or the size its waiver accepts.
    split: The basis its document is split on, one of the `DocSplit` values.
  """

  # The file.
  path: Path
  # Its counted size in bytes.
  size: int
  # The bar it crossed in bytes: the limit, or the size its waiver accepts.
  limit: int
  # The basis its document is split on, one of the `DocSplit` values.
  split: str


def count_bytes(text: str) -> int:
  """
  Count the bytes of a document that its limit applies to.

  Guarantees:
    - The `# History` and `# Review log` journals a review keeps are never counted; a section of the same name
      without the journal's tag is counted.

  Args:
    text: The document's full text.

  Returns:
    The UTF-8 size of the text without the journals a review keeps in it.
  """

  # Contract:
  # The `# History` and `# Review log` journals a review keeps are NEVER counted; a section of the same
  # name without the journal's tag is counted.

  # the frontmatter counts whole, and a comment line in it is no heading
  _values, end = spec_frontmatter.parse(text)
  lines = spec_frontmatter.split_lines(text[end:], keepends = True)
  fenced = spec_frontmatter.fenced_lines([ line.rstrip("\r\n") for line in lines ])
  size = len(text[:end].encode("utf-8"))

  # a journal runs from its heading to the next H1 heading outside a fence
  in_journal = False
  for index, line in enumerate(lines):
    if not fenced[index] and _H1_RE.match(line):
      tag = _JOURNALS.get(line.strip())
      below = next(( row.strip() for row in lines[index + 1:] if row.strip() ), "")
      in_journal = tag is not None and below == tag
    if not in_journal:
      size += len(line.encode("utf-8"))
  return size


def measure(repo: Path, doc: Path) -> SizeRecord:
  """
  Measure one document of the catalog against the limit of its type.

  Guarantees:
    - No declaration yields a limit above 70 KB: a project may lower a limit and never raise it past that.
    - A part takes the limit of the document it belongs to.
    - A waiver holds only on a document that is never split, and only while the size is within the waiver's
      `max_bytes`.

  Args:
    repo: The directory holding the catalog's `.claude/lazy.settings.json`.
    doc: The document or a part of one.

  Returns:
    The document's size record.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When the document is not UTF-8 text or lies outside `repo`, the settings cannot be read, or a
      declaration the limit depends on is invalid.
  """

  # Domain(spec.lifecycle):
  # # How large one file of a document may be
  # A file of a reviewed document has a size limit, so that an expert can take it in at one reading. The kind of the
  # document sets the limit. A product may set its own limit, never above the ceiling common to all documents. The
  # description of a change has a lower limit of its own and is never divided. A part has the limit of the document
  # it belongs to and is measured on its own. The journals a review keeps in a document do not count. A kind that is
  # not reviewed, such as a request, has no limit.

  # Contract:
  # No declaration yields a limit above 70 KB: a project may lower a limit and NEVER raise it past that.

  # Contract:
  # A part MUST take the limit of the document it belongs to.

  # Contract:
  # A waiver holds only on a document that is never split, and only while the size is within the waiver's
  # `max_bytes`.

  text = spec_paths.read_text(doc)
  size = count_bytes(text)
  limit, split = _find_limit(repo, find_typed(doc))

  # guard: a document without a limit has nothing to waive
  if limit is None:
    return SizeRecord(size, None, split, False, None)
  waiver = spec_frontmatter.read_mapping(text, _WAIVER_KEY)

  # guard: no waiver, so the limit alone decides
  if waiver is None:
    return SizeRecord(size, limit, split, False, None)
  accepted, error = _read_waiver(waiver, split)
  return SizeRecord(size, limit, split, error is None and size <= accepted, error)


def list_over(repo: Path, doc: Path) -> list[OverRecord]:
  """
  List the files of a document that are above their limit and not covered by a valid waiver.

  Guarantees:
    - A record's `limit` is the bar the file crossed: the size a valid waiver accepts when the file outgrew one,
      else the limit of its document.

  Args:
    repo: The directory holding the catalog's settings.
    doc: The document.

  Returns:
    One record per such file, the document first, then its parts sorted by path.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When a file is not UTF-8 text, or the settings or the declaration the limit depends on are invalid.
  """

  # Contract:
  # A record's `limit` is the bar the file crossed: the size a valid waiver accepts when the file outgrew one, else
  # the limit of its document.

  found: list[OverRecord] = []
  for path in ( doc, *doc_parts.list_parts(doc) ):
    record = measure(repo, path)

    # guard: a file within its limit, or within its waiver, is as it should be
    if record.limit is None or not record.is_over or record.waived:
      continue

    # a waiver the text outgrew names the bar that was crossed
    waiver = spec_frontmatter.read_mapping(spec_paths.read_text(path), _WAIVER_KEY)
    is_valid = waiver is not None and record.waiver_error is None
    limit = _read_waiver(waiver, record.split)[0] if waiver is not None and is_valid else record.limit
    found.append(OverRecord(path, record.size, limit, record.split))
  return found


def add_waiver(text: str, reason: str, max_bytes: int) -> str:
  """
  Write a waiver of the size limit into a document's frontmatter.

  Args:
    text: The document's full text, which has a frontmatter block.
    reason: Why the text cannot be shortened, on one line.
    max_bytes: The size the document may have, in bytes.

  Returns:
    The text with the waiver in place of an earlier one; every other line stays as it was.

  Raises:
    ValueError: When the reason is empty or runs over several lines, or the text has no frontmatter.
  """
  # guard: an excess is accepted only for a stated reason, and a reason is one line
  if not reason.strip() or len(reason.splitlines()) != 1:
    raise ValueError("the reason of a waiver is one non-empty line")
  end = spec_frontmatter.parse(text)[1]

  # guard: a waiver lives in the frontmatter
  if not end:
    raise ValueError("the document has no frontmatter")

  # the earlier waiver goes with its fields, and the new one closes the block
  lines: list[str] = []
  is_old = False
  for line in text[:end].splitlines(keepends = True):
    is_old = line.startswith(f"{_WAIVER_KEY}:") or (is_old and line[:1] in ( " ", "\t" ))
    if not is_old:
      lines.append(line)
  fence = max(index for index, line in enumerate(lines) if line.strip() == _FENCE)
  lines[fence:fence] = [
      f"{_WAIVER_KEY}:\n", f"  {_WAIVER_REASON}: {json.dumps(reason.strip(), ensure_ascii = False)}\n",
      f"  {_WAIVER_MAX_BYTES}: {max_bytes}\n",
  ]
  return "".join(lines) + text[end:]


def find_typed(doc: Path) -> Path:
  """
  Find the document whose type decides a file's limit.

  Args:
    doc: A document or a part, itself a lone file or the note of its own folder, at any depth.

  Returns:
    The document the file belongs to; the file itself when it is a document or names no owner that exists. When an
    owner further up is missing, or owners name each other, the last part reached.

  Raises:
    OSError: When a file cannot be read.
  """
  top = doc_paths.home(doc)
  current = doc
  seen = { doc }

  # each step goes from a part to the file it names as its owner, so a subpart reaches the document through its part
  while not doc_paths.is_document(current) and (name := doc_paths.read_owner(current)):
    folders = [ folder for folder in current.parents if folder == top or top in folder.parents ]
    owner = next(( place for folder in folders if (place := doc_paths.locate(folder, name)).is_file()
                   and place not in seen ), None)

    # guard: an owner that is missing or already passed ends the walk
    if owner is None:
      break
    seen.add(owner)
    current = owner
  return current


def _find_limit(repo: Path, doc: Path) -> tuple[int | None, str]:
  """
  Find the limit and the split basis of a typed document.

  Args:
    repo: The directory holding the catalog's settings.
    doc: The typed document.

  Returns:
    A `(limit, split)` pair, the limit in bytes; `(None, "none")` for a file without a reviewed type.

  Raises:
    OSError: When the document cannot be read.
    ValueError: When the settings cannot be read or the type's declaration is invalid.
  """
  rel = doc.resolve().relative_to(repo.resolve()).as_posix()
  product, record = resolve_product.effective_record_by_path(repo, rel, catalog_guidelines = {})
  doc_type = spec_doc_types.doc_type_of(doc)
  declaration = spec_doc_types.resolve(repo, doc_type, product)

  # guard: only a type that goes through review has a limit; a request and a journal carry none
  if declaration is None or not declaration[DocTypeFlag.REVIEW]:
    return None, DocSplit.NONE
  max_kb, split = declaration[DocTypeFlag.MAX_KB], declaration[DocTypeFlag.SPLIT]

  # guard: a limit that is no positive whole number names no size
  if not isinstance(max_kb, int) or isinstance(max_kb, bool) or max_kb <= 0:
    raise ValueError(f"document type {doc_type!r}: `{DocTypeFlag.MAX_KB}` is {max_kb!r}, "
                     "not a positive whole number")

  # guard: an unknown basis cannot say whether the document may be split
  if split not in DocSplit.ALL:
    raise ValueError(f"document type {doc_type!r}: `{DocTypeFlag.SPLIT}` is {split!r}, "
                     f"not one of {', '.join(DocSplit.ALL)}")
  max_kb = min(max_kb, spec_doc_types.MAX_KB)

  # the description of a change is the same document type as a feature's design, so the asset's type decides
  if doc_type == _CHANGE_DOC_TYPE and _is_change(doc, record or {}):
    return min(max_kb, _CHANGE_MAX_KB) * _KB, DocSplit.NONE
  return max_kb * _KB, split


def _is_change(doc: Path, record: dict) -> bool:
  """
  Tell whether a document belongs to a change asset.

  Args:
    doc: The document.
    record: The effective record of the product that holds it.

  Returns:
    True when the asset's type is `change` or an alias of it.

  Raises:
    OSError: When a file cannot be read.
    ValueError: When the asset's type is an alias whose base is invalid.
  """
  folder = doc_paths.home(doc)
  note = folder / f"{folder.name}{_MD_SUFFIX}"

  # guard: a folder without a note is no asset
  if not note.is_file():
    return False
  asset_type = asset_types.type_of(note)
  return _CHANGE in ( asset_type, asset_types.alias_base(asset_type, record) )


def _read_waiver(waiver: dict[str, str], split: str) -> tuple[int, str | None]:
  """
  Read a document's waiver.

  Args:
    waiver: The fields of the `size-waiver` mapping.
    split: The document's split basis.

  Returns:
    The accepted size in bytes and None, or 0 and what is wrong with the waiver.
  """
  # guard: a document that can be split is split, never waived
  if split != DocSplit.NONE:
    return 0, f"`{_WAIVER_KEY}` is not accepted on a document that can be split"

  # guard: an excess is accepted only for a stated reason
  if not waiver.get(_WAIVER_REASON, "").strip():
    return 0, f"`{_WAIVER_KEY}` has no `{_WAIVER_REASON}`"
  max_bytes = waiver.get(_WAIVER_MAX_BYTES, "")

  # guard: without a size the waiver would cover any growth
  if not _WHOLE_NUMBER_RE.fullmatch(max_bytes):
    return 0, f"`{_WAIVER_KEY}` has no whole number in `{_WAIVER_MAX_BYTES}`"
  return int(max_bytes), None


def main(argv: list[str]) -> int:
  """
  Run the `doc-size` subcommand: print one document's size record as JSON.

  Args:
    argv: Subcommand argv tail, `<file> [--cwd DIR]`.

  Returns:
    Exit code: 0 on success, 2 when the document or the settings cannot be read (the message goes to stderr).

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs doc-size")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("file", type = Path)
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a relative file is named from the directory the catalog is looked up from
  doc = ( Path(args.cwd) / args.file if args.cwd else args.file ).resolve()
  try:
    record = measure(spec_locator.query_settings_root(args.cwd), doc)
  except (OSError, ValueError) as error:
    sys.stderr.write(f"doc-size: {error}\n")
    return 2
  # waiver: `_asdict` is the public NamedTuple method, underscored only to avoid clashing with field names
  print(json.dumps({ **record._asdict(), _OUT_IS_OVER: record.is_over }))
  return 0


def main_over(argv: list[str]) -> int:
  """
  Print the files of a document that are above their limit, as a JSON list.

  Args:
    argv: Subcommand argv tail, `<file> [--cwd DIR]`.

  Returns:
    Exit code: 0 on success, 2 when a file or the settings cannot be read (the message goes to stderr).

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs size-over")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("file")
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    repo = spec_locator.query_repo_root(args.cwd).resolve()
    doc = ( repo / args.file ).resolve()
    found = list_over(spec_paths.find_settings_root(doc.parent), doc)
    # waiver: `_asdict` is the public NamedTuple method, underscored only to avoid clashing with field names
    answer = [ { **record._asdict(), _OUT_PATH: record.path.relative_to(repo).as_posix() } for record in found ]
  except (OSError, ValueError, RuntimeError) as error:
    sys.stderr.write(f"size-over: {error}\n")
    return 2
  print(json.dumps(answer, ensure_ascii = False))
  return 0


def main_waive(argv: list[str]) -> int:
  """
  Print a document's new text, read from stdin, with a waiver of its size limit.

  Guarantees:
    - The printed text is within the waiver it carries, with room above its present size.

  Args:
    argv: Subcommand argv tail, `<file> --reason R [--cwd DIR]`.

  Returns:
    Exit code: 0 with the text on stdout, 2 when the document takes no waiver, cannot be read, or the reason is not
    one non-empty line (the message goes to stderr).

  Raises:
    SystemExit: With code 2, when an argument is missing or unknown.
  """

  # Domain(spec.lifecycle):
  # # An author may keep a document above its limit
  # A document whose kind is never divided may stay above its limit when nothing can be cut without losing a
  # decision. The author states why, and the document records the reason with a size a little above the present one.
  # Within that size nobody asks again; once the document outgrows it, the author shortens the text first. A
  # document that can be divided takes no such reason.

  # Contract:
  # The printed text MUST be within the waiver it carries, with room above its present size, so it is not reported
  # over its limit again until it outgrows the accepted size.

  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs size-waive")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("file")
  # waiver: argparse CLI signature -- required option flag
  parser.add_argument("--reason", required = True)
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)
  try:
    doc = ( spec_locator.query_repo_root(args.cwd).resolve() / args.file ).resolve()
    limit, split = _find_limit(spec_paths.find_settings_root(doc.parent), find_typed(doc))
    text = sys.stdin.buffer.read().decode("utf-8")

    # guard: only an undivided document above its limit has an excess to accept
    if limit is None or split != DocSplit.NONE or count_bytes(text) <= limit:
      raise ValueError(f"the document takes no waiver: {doc.name}")
    size = count_bytes(add_waiver(text, args.reason, limit))
    room = -( -size * ( _PERCENT + _WAIVER_ROOM ) // ( _PERCENT * _KB ) ) * _KB
    answer = add_waiver(text, args.reason, room)
  except (OSError, ValueError, RuntimeError) as error:
    sys.stderr.write(f"size-waive: {error}\n")
    return 2
  sys.stdout.write(answer)
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
