"""
How a document or a folder-note of the catalog records the sources it was populated from.
"""
from __future__ import annotations

import datetime as _dt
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
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import Section  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_markers import Markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_paths import read_text, write_text_atomic  # noqa: E402


# Frontmatter key listing the sources that populated a document.
_SOURCES_KEY = "spec_source_requests"
# Sub-heading marking a folder-note's list of sources.
_SOURCES_H2 = "## Source requests"
# Heading marking the section a running review logs its rounds in.
_REVIEW_LOG_H1 = "# Review log"
# Sub-heading marking an unmigrated note's history log.
_HISTORY_H2 = "## History"
# The start document of a type that declares none.
_DEFAULT_START_DOC = "design.md"
# The type of a folder-note that names none.
_DEFAULT_KIND = "change"


def parse_frontmatter(text: str) -> tuple[dict, int]:
  """
  Parse a markdown file's YAML frontmatter into a flat dict + end offset.

  Args:
    text: Full file text.

  Returns:
    Two-tuple `(values, fm_end)` where `values` carries scalar and list-typed entries
    and `fm_end` is the byte offset of the first character after the closing fence.
    Returns `({}, 0)` when no frontmatter is present.
  """
  block, fm_end = spec_frontmatter.block(text)

  # each line is a key, a list item under the open key, or noise
  values: dict = {}
  current_list_key: str | None = None
  for line in block.splitlines():
    stripped = line.strip()

    # guard: skip blank lines and comment markers
    if not stripped or stripped.startswith("#"):
      continue

    # a list continuation line (`- value`, indented or not) joins the open list key
    if stripped.startswith("- ") and current_list_key:
      values[current_list_key].append(spec_frontmatter.strip_comment(stripped[2:].strip()).strip('"').strip("'"))
      continue

    # guard: not a key:value line
    if ":" not in line:
      continue

    # the key and its value, with any trailing comment dropped
    key, _, raw_val = line.partition(":")
    key = key.strip()
    val_str = spec_frontmatter.strip_comment(raw_val.strip())

    # guard: empty key
    if not key:
      continue

    # an empty value opens a list under this key; any other value closes the open list
    if val_str == "":
      current_list_key = key
      values[key] = []
    else:
      values[key] = val_str
      current_list_key = None
  return values, fm_end


def set_fm_list(fm_text: str, key: str, values: list[str]) -> str:
  """
  Add or replace a `key:` list block inside a `---`-delimited frontmatter block.

  Args:
    fm_text: Full frontmatter text including the opening / closing fences.
    key: List-typed key name.
    values: Replacement member list, each rendered as a YAML scalar (quoted only when YAML
      would otherwise read it differently).

  Returns:
    Frontmatter text with the list set; an existing inline or multi-line list is replaced in
    place, a missing key is appended before the closing fence.
  """
  return spec_frontmatter.write_list(fm_text, key, values)


def today_iso() -> str:
  """
  Return today's UTC date in `YYYY-MM-DD` form.

  Returns:
    ISO-formatted date string.
  """
  return _dt.datetime.now(_dt.UTC).date().isoformat()


# ----------------------------------------------------------------------------------------
class SourceAttribution:
  """
  Record of the sources an authored document was populated from.

  Responsibilities:
    - Resolve an asset's primary doc from its declared asset type.
    - Track a doc's `spec_source_requests` frontmatter and its `## Requests` body projection,
      without duplicating an already-listed source.
  """

  @staticmethod
  def primary_doc_for_kind(kind: str, record: dict | None = None) -> str:
    """
    Return the entity's primary doc filename.

    Args:
      kind: The asset type the entity was spawned as.
      record: The owning product's settings record, so a product-declared type resolves its own
        `start_doc`; `None` consults only the shipped declarations.

    Returns:
      The filename half of the type's declared `start_doc`, falling back to `design.md` for a
      type that declares none.
    """
    name, _doc_type = asset_types.start_doc(kind, record or {})
    return name or _DEFAULT_START_DOC

  @staticmethod
  def read_kind_from_folder_note(folder_note: Path) -> str:
    """
    Read the entity kind a folder-note declares in its own frontmatter.

    Args:
      folder_note: Path to the entity's `<slug>/<slug>.md` folder-note.

    Returns:
      The note's own `spec_asset_type`, or `change` when the note carries none or does not exist.
    """
    declared = asset_types.type_of(folder_note) if folder_note.is_file() else ""
    return declared or _DEFAULT_KIND

  @staticmethod
  def ensure_source_request(doc_path: Path, source_wikilink: str,
                            source_title: str) -> bool:
    """
    Add the source to `spec_source_requests` frontmatter and re-project the body bullet list.

    Guarantees:
      - Never appends a source already listed in `spec_source_requests`.
      - The frontmatter list and the body `# Sources` / `## Requests` projection stay in step.

    Args:
      doc_path: Path to the target authored doc.
      source_wikilink: The source document's wikilink target.
      source_title: Display gloss for the wikilink bullet.

    Returns:
      `True` when the doc text changed, `False` when the source was already listed.
    """

    # Contract:
    # Once a source is listed in the doc's `spec_source_requests`, this method MUST NOT
    # append it again on a later call; the frontmatter list and the body `# Sources` /
    # `## Requests` projection MUST stay in step, so a caller reading either sees the same
    # set of sources ever recorded through this method.

    # the doc split into its frontmatter and body, the two projections this method keeps in step
    text = read_text(doc_path)
    values, fm_end = parse_frontmatter(text)

    # the entries already listed, each reduced to its bare wikilink target
    listed = [ raw.strip().strip('"').strip("'").split("|")[0].strip("[]")
               for raw in values.get(_SOURCES_KEY) or [] ]

    # guard: idempotent — source already listed
    if source_wikilink in listed:
      return False

    # the source joins both projections, frontmatter list and body section, in one write
    write_text_atomic(doc_path,
                      SourceAttribution.append_source_requests_fm(text[:fm_end], f"[[{source_wikilink}]]")
                      + SourceAttribution._project_requests_body(text[fm_end:], [ *listed, source_wikilink ],
                                                                 source_wikilink, source_title))
    return True

  @staticmethod
  def append_source_requests_fm(fm_text: str, member: str) -> str:
    """
    Append `member` to the `spec_source_requests:` frontmatter list (create when absent).

    Args:
      fm_text: Full frontmatter text.
      member: Wikilink-bracketed reference to append (e.g. `[[path/to/doc]]`).

    Returns:
      Frontmatter text with the member appended to the list, or with the list
      created when the key was previously absent.
    """
    return spec_frontmatter.write_list(
        fm_text, _SOURCES_KEY,
        [ *spec_frontmatter.read_list(fm_text, _SOURCES_KEY), member ])

  @staticmethod
  def _project_requests_body(body: str, targets: list[str], source_wikilink: str,
                             source_title: str) -> str:
    """
    Re-project the `## Requests` bullets from every source the doc lists, keeping existing bullets.

    The new source's bullet shows `source_title` and today's date.

    Args:
      body: Doc body (post-frontmatter).
      targets: Every source wikilink target the frontmatter lists, the new one included.
      source_wikilink: Wikilink target of the source being recorded.
      source_title: Display text for the new source's bullet.

    Returns:
      Body with the projection markers holding one bullet per listed source; the `# Sources`
      container and `## Requests` sub-section are created on demand when absent.
    """
    # the shared projection keeps every listed source's bullet and dates the new one today
    return Markers().project_requests(body, targets, today = today_iso(),
                                      displays = { source_wikilink: source_title })


# ----------------------------------------------------------------------------------------
class FolderNote:
  """
  Folder-note edits — appends the source wikilink to `## Source requests`.
  """

  @staticmethod
  def append_source_request(folder_note: Path, source_wikilink: str,
                            source_title: str) -> bool:
    """
    Append `- [[<wikilink>|<display>]] — <today>` to the folder-note's `## Source requests` section.

    Unions the same bullet into the `spec_source_requests` frontmatter list, the set `seed-doc`
    copies onto checkbox-seeded docs; a re-run against an already-listed source changes neither
    projection.

    Guarantees:
      - The `spec_source_requests` frontmatter list and the `## Source requests` body section
        stay in step; after a successful append, both carry the same wikilink.
      - Never appends a wikilink already present under either projection.

    Args:
      folder_note: Path to `<slug>/<slug>.md`.
      source_wikilink: The source document's wikilink target.
      source_title: Display gloss for the bullet.

    Returns:
      `True` when the folder-note changed, `False` when the bullet was already present
      (idempotent re-run).
    """

    # Contract:
    # Every append MUST keep the `spec_source_requests` frontmatter list and the
    # `## Source requests` body section in step: both carry the same wikilink, the
    # frontmatter entry quoted, so a caller reading only the frontmatter sees the full
    # union of sources ever appended through this method. A wikilink already present
    # under either projection MUST NOT be appended again.

    # the note's current text, the only thing the idempotence check reads
    text = read_text(folder_note)

    # guard: idempotent — the note already links this source under either projection
    if f"[[{source_wikilink}]]" in text or f"[[{source_wikilink}|" in text:
      return False

    # the new bullet, dated today
    bullet = f"- [[{source_wikilink}|{source_title}]] — {today_iso()}"

    # an existing section takes the bullet at its end; a missing one is created around it
    match = re.search(
        rf"(?ms)^{re.escape(_SOURCES_H2)}\s*$(.*?)(?=^## \S|^# \S|\Z)", text,
    )
    if match:
      cleaned = match.group(1).rstrip("\n")
      new_text = (text[:match.start(1)] + cleaned + ("\n\n" if cleaned else "\n") + bullet + "\n"
                  + text[match.end(1):])
    else:
      # the new section goes above the first of the protected `# History` and `# Review log` H1s, else above an
      # unmigrated note's legacy `## History` heading, else at the end, so it never lands inside a protected section
      protected = [ idx for idx in (text.find(f"\n{Section.HISTORY}\n"), text.find(f"\n{_REVIEW_LOG_H1}\n"))
                    if idx >= 0 ]
      hist_idx = min(protected, default = text.find(f"\n{_HISTORY_H2}\n"))
      block_text = f"{_SOURCES_H2}\n\n{bullet}\n\n"
      if hist_idx >= 0:
        new_text = text[:hist_idx + 1] + block_text + text[hist_idx + 1:]
      else:
        new_text = text.rstrip() + "\n\n" + block_text

    # the frontmatter union is what seed-doc copies onto checkbox-seeded docs — the body bullet
    # alone is invisible to it, so both projections are maintained together
    _fm_values, fm_end = parse_frontmatter(new_text)
    write_text_atomic(folder_note,
                      SourceAttribution.append_source_requests_fm(new_text[:fm_end], f"[[{source_wikilink}]]")
                      + new_text[fm_end:])
    return True
