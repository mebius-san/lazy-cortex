"""
The counters in the note of a requests folder.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_keys  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_lockit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The markers of the counted region of a folder note.
_STATS_START = "<!-- spec:stats:start -->"
_STATS_END = "<!-- spec:stats:end -->"
_REGION_RE = re.compile(re.escape(_STATS_START) + r".*?" + re.escape(_STATS_END), re.DOTALL)

# The total's line and the line of one status under it.
_ITEM = "- {count} {label}"
_SUB_ITEM = "  - {count} {label}"

# The locale key of the total's word in each plural form, and of each status.
_TOTAL_KEYS = { form: f"stats.request.{form}" for form in ( "one", "few", "many" ) }
_STATUS_KEYS = { status: f"stats.request-status.{status}" for status in pilot_keys.RequestStatus.ALL }


def refresh_text(folder: Path, *, changes: Mapping[Path, str] | None = None) -> str | None:
  """
  Render the note of a requests folder with fresh counters.

  Nothing on disk changes. A request that is not UTF-8 text is left out of the counts, unless it is about to get
  a status.

  Args:
    folder: The requests folder.
    changes: Requests whose status is about to change, by their present path, with the status they are about to get.

  Returns:
    The note's new text; None when the folder has no note, the note carries no counted region, or nothing changes.

  Raises:
    OSError: When the folder, its note or a request cannot be read.
    ValueError: When the folder's note is not UTF-8 text, or the settings file does not read as a JSON object.
    RuntimeError: When the project's language cannot be resolved.
  """
  note = folder / pilot_requests.REQUESTS_NOTE

  # guard: a folder without a note counts nowhere
  if not note.is_file():
    return None
  text = pilot_paths.read_text(note)

  # guard: a note without the region keeps no counters
  if _REGION_RE.search(text) is None:
    return None

  # the note's own language wins over the project's
  own, _end = pilot_frontmatter.parse(text)
  lang = own.get(pilot_keys.DocKey.LANGUAGE)
  if not lang:
    lang = pilot_lockit.resolve_repo_language(pilot_paths.find_settings_root(folder))

  # a replacement function keeps the rendered text literal; an unchanged note is reported as one
  region = f"{_STATS_START}\n{_render(_count(folder, changes or {}), lang)}\n{_STATS_END}"
  new = _REGION_RE.sub(lambda _match: region, text)
  return new if new != text else None


def _count(folder: Path, changes: Mapping[Path, str]) -> dict[str, int]:
  """
  Count the requests of a folder and its archive by status.

  Args:
    folder: The requests folder.
    changes: Requests whose status is about to change, with the status they are about to get.

  Returns:
    The number of requests per known status, in display order; a request with another status, or none, is left out,
    and so is one that is not UTF-8 text and is not about to get a status.

  Raises:
    OSError: When the folder, its archive or a request cannot be read.
  """

  # Domain(pilot.requests):
  # # Archived requests stay in the folder's counts
  # The summary of the requests folder counts the archived requests together with the open ones. Archiving changes
  # where an applied request lies and not what became of it, so it never changes the total or the count of any
  # status.

  pending = { path.resolve(): status for path, status in changes.items() }
  counts = dict.fromkeys(pilot_keys.RequestStatus.ALL, 0)
  for place in ( folder, pilot_requests.archive_of(folder) ):
    for request in pilot_requests.list_requests(place):
      # the status a request is about to get stands for the one it carries now
      status = pending.get(request.resolve())
      if status is None:
        try:
          values, _end = pilot_frontmatter.parse(pilot_paths.read_text(request))
        # guard: a file that is not UTF-8 text states no status, and must not stop every other request
        except UnicodeDecodeError:
          continue
        status = values.get(pilot_keys.DocKey.REQUEST_STATUS)
      if status in counts:
        counts[status] += 1
  return counts


def _render(counts: Mapping[str, int], lang: str) -> str:
  """
  Write the counters as a markdown list.

  Args:
    counts: The number of requests per status, in display order.
    lang: The language of the words.

  Returns:
    The total, with one nested line per status that has any requests.
  """
  total = sum(counts.values())
  word = pilot_lockit.Lockit.text(_TOTAL_KEYS[pilot_lockit.plural_form(total, lang)], lang)

  # the total heads the list, each status that has any requests nests under it
  return "\n".join([
      _ITEM.format(count = total, label = word),
      *( _SUB_ITEM.format(count = count, label = pilot_lockit.Lockit.text(_STATUS_KEYS[status], lang))
         for status, count in counts.items() if count ),
  ])
