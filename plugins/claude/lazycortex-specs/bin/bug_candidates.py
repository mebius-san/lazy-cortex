"""
Logic behind the `lazycortex-specs bug-candidates [--slug <slug>] [--cwd DIR]` verb.

The verb lists the bug assets of every product of the spec catalog, so that a tester proposing a bug and the
coordinator materializing the proposal find an existing bug wherever its product is.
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
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime
# via sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_keys import AssetTypeKey, Gate, Section, SpecKey, SpecValue  # noqa: E402


_ENCODING = "utf-8"
_MD_SUFFIX = ".md"
_SPEC_PATH_KEY = "spec_path"
_BUG_TYPE = "bug"
_WIKILINK_OPEN = "[["
_WIKILINK_CLOSE = "]]"
_HEADING_PREFIX = "# "
_COMMENT_PREFIX = "<!--"
_TAG_PREFIX = "#"

# Result keys of one bug record
BUGS = "bugs"
PRODUCT = "product"
TARGET = "target"
LINK = "link"
SLUG = "slug"
SUMMARY = "summary"
STATE = "state"

# The states a bug record names
STATE_OPEN = "open"
STATE_RELEASED = "released"
STATE_CANCELLED = "cancelled"


def _read_summary(text: str) -> str:
  """
  Read the first line of prose under a note's `# Summary` heading.

  Args:
    text: The note's full text.

  Returns:
    The first line of the section that is neither blank, a comment nor a tag line; empty when there is none.
  """
  inside = False
  for line in spec_frontmatter.split_lines(text):
    stripped = line.strip()

    # the summary section starts at its heading and ends at the next top-level heading
    if stripped.startswith(_HEADING_PREFIX):
      if inside:
        return ""
      inside = stripped == Section.SUMMARY
      continue

    # guard: only prose inside the section counts; blanks, comments and the owner tag do not
    if not inside or not stripped or stripped.startswith(( _COMMENT_PREFIX, _TAG_PREFIX )):
      continue
    return stripped
  return ""


def _read_state(fm_values: dict) -> str:
  """
  Name where a bug stands on its ladder.

  Args:
    fm_values: The bug note's parsed frontmatter.

  Returns:
    `released`, `cancelled` or `open`.
  """

  # Domain(spec.lifecycle):
  # # Where a bug stands when a new defect is matched against it
  # A bug whose fix has shipped is released, a bug abandoned without a fix is cancelled, and every other bug is
  # open. A new defect that matches an open bug is that bug again; one that matches a released or cancelled bug
  # means the bug has come back.

  # a shipped fix first, then an abandoned bug, else the bug is still open
  if flip_gate.is_true(fm_values, Gate.RELEASED):
    return STATE_RELEASED
  if flip_gate.is_true(fm_values, Gate.SPEC_CANCELLED):
    return STATE_CANCELLED
  return STATE_OPEN


def find_all_bugs(repo: Path, *, slug: str = "") -> list[dict]:
  """
  List the bug assets of every product of the spec catalog.

  Guarantees:
    - The list covers every product of the catalog, never only one, and holds only assets whose type is the bug type
      or an alias of it.
    - Each record names the owning product, the folder relative to that product's root and the state `open`,
      `released` or `cancelled`.

  Args:
    repo: The settings root of the catalog.
    slug: When given, only the bugs whose folder carries exactly this name.

  Returns:
    One record per bug, sorted by its link: `{"product", "target", "link", "slug", "summary", "state"}`.

  Raises:
    ValueError: If the merged settings cannot be read.
  """

  # Contract:
  # The list MUST cover every product of the catalog, never only one, and MUST hold only assets whose type is the
  # bug type or an alias of it. Each record MUST name the owning product, the folder relative to that product's
  # root and the state `open`, `released` or `cancelled`.

  # Domain(spec.lifecycle):
  # # A defect is matched against the bugs of the whole catalog
  # A defect found in one product may sit in the code of another, and that product may already track it as a bug.
  # So the search for an existing bug covers every product of the catalog, and each bug found names the product
  # that owns it.

  # the registry the products are resolved in, and the root every link is relative to
  registry = resolve_product.read_runtime_products(repo)
  content_root = spec_paths.spec_content_root(repo)
  bugs: list[dict] = []

  # every status note of the catalog, whatever product it sits in
  for dirpath, dirnames, filenames in os.walk(content_root):
    dirnames.sort()
    here = Path(dirpath)
    note = here / f"{here.name}{_MD_SUFFIX}"

    # guard: only a folder holding its own note can be an asset, and only one of the wanted name
    if note.name not in filenames or (slug and here.name != slug):
      continue

    # the note's frontmatter, its type and its owning product
    fm_values, _end = spec_frontmatter.parse(note.read_text(encoding = _ENCODING))
    asset_type = str(fm_values.get(AssetTypeKey.TYPE, "")).strip()

    # guard: only a typed status note is an asset
    if fm_values.get(SpecKey.ROLE, "").strip() != SpecValue.ROLE_STATUS or not asset_type:
      continue
    key, record = resolve_product.effective_record_by_path(repo, note.relative_to(repo).as_posix(),
                                                           products = registry, catalog_guidelines = {})

    # guard: only a bug, by its own type or an alias of it, under a known product
    if key is None or ( asset_types.alias_base(asset_type, record or {}) or asset_type ) != _BUG_TYPE:
      continue

    # the record, named relative to the product's root and to the content root
    product_root = content_root / str(( record or {} ).get(_SPEC_PATH_KEY, ""))
    rel = note.relative_to(content_root).as_posix()
    bugs.append({
        PRODUCT: key,
        TARGET: asset_shelves.read_token(product_root, here),
        LINK: f"{_WIKILINK_OPEN}{rel[: -len(_MD_SUFFIX)]}{_WIKILINK_CLOSE}",
        SLUG: here.name,
        SUMMARY: _read_summary(note.read_text(encoding = _ENCODING)),
        STATE: _read_state(fm_values),
    })

  # one stable order on every run
  return sorted(bugs, key = lambda bug: bug[LINK])


def main(argv: list[str]) -> int:
  """
  Print the bug assets of the whole catalog as one JSON object.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 on success, 1 when the settings cannot be read.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs bug-candidates")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--slug", default = "")
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # the catalog's settings root, from the given directory or the process's own
  try:
    root = spec_locator.query_settings_root(args.cwd)
    bugs = find_all_bugs(root, slug = args.slug)
  except ValueError as error:
    sys.stderr.write(f"bug-candidates: {error}\n")
    return 1

  # the whole list as one JSON line
  print(json.dumps({ BUGS: bugs }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
