"""
How a finished writer's job lands in the parts of the document under review.

A writer returns the document first and may return parts of it after that. A returned part is grafted onto the part as
it stands, the way the document itself is, and is marked as changed in this review; every other returned file is an
attachment and is copied.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection, Iterable, Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import atomic_io as _atomic_io  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import body as _body  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import core_settings as _core_settings  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import frontmatter as _fm  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import git_ops as _git_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# `import parser` is the local sibling parser.py, not the removed stdlib module
import parser as _parser  # noqa: E402  # pylint: disable=import-error,wrong-import-position,deprecated-module
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import reapply as _reapply  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
import review_coordinator_dispatch as _coordinator_dispatch  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_parts as _parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import review_spec_doc as _spec_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from errors import GitOpsError, PayloadError  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from keys import Phase, Trailer  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_MD_SUFFIX = ".md"
# A returned text's link to a returned file (an inline link, a reference definition, an HTML `src`): what opens it,
# and the file's name behind the `result/` prefix.
RESULT_LINK_RE = re.compile(
    r"""(?P<open>\(|\]:[ \t]*|src[ \t]*=[ \t]*["'])result/(?P<name>[^)"'\s]+)""")
_OPEN = "open"
_NAME = "name"

# The group of a listed part's title.
_TITLE = "title"
# The section of a split document that lists its parts, and one line of that list: its first link.
_PARTS_TITLE = "Parts"
_PART_LINE_RE = re.compile(
    r"^[ ]{0,3}(?:[-*+]|[0-9]+[.)])[ \t]+\[(?P<title>[^\]\n]+)\]\(<?(?P<place>[^()<>#\n]+?)>?\)", re.MULTILINE)
# The bare name of the file that keeps a split document's history.
_HISTORY_STEM = "history"


def graft(
    text: str, agent_body: str, *, ending: str, owner: tuple[str, str] | None = None, position: str | None = None,
) -> str:
  """
  Put a writer's answer into a file of the document under review.

  Args:
    text: The file's text as it stands, LF outside its fenced code blocks.
    agent_body: The returned body, or the writer's own section with its heading and tag.
    ending: The file's line ending, which the answer's fenced code blocks take.
    owner: The expert and the section of a section writer; None for a main writer.
    position: Where a section writer's new section goes, or None for the default place.

  Returns:
    The file's new text, with the answered questions and decision candidates taken out.
  """
  # the payload's fenced blocks take the document's ending now, since the write-back conversion
  # never reaches inside a fence; every other line stays LF through the whole pipeline
  agent_body = _atomic_io.to_fence_ending(agent_body, ending)

  # a fence the agent left open would swallow every operator section grafted after the payload
  agent_body = _parser.close_open_fence(agent_body, ending)

  # graft the response onto the operator's current text via the reapply pipeline
  grafted = _reapply.reapply(
      operator_text = text,
      agent_body = agent_body,
      phase = Phase.MAIN if owner is None else Phase.SECTION,
      agent_frontmatter_overlay = {},
      owned_owner = owner,
      section_layout = { owner: position } if owner is not None and position is not None else None,
  )
  return strip_answered(grafted.text)


def strip_answered(text: str) -> str:
  """
  Take the answered questions and decision candidates out of a file's text.

  Guarantees:
    - A text that holds none comes back identical, so comparing the two tells whether it held one.

  Args:
    text: The file's text.

  Returns:
    The text without them; the same text when it holds none.
  """

  # Contract:
  # A text with no answered question or decision candidate comes back identical, so a caller may compare the two to
  # learn whether it held one.

  # Domain(review.markup):
  # # An answered question leaves with the round that took it in
  # A question the operator has answered, or a decision candidate the operator has settled, is spent once a writer's
  # turn has landed: its block is taken out of the text. A block left behind would read as a new answer and reopen
  # the round again and again. This holds for every file of a split document, a part the writer did not return
  # included.

  # an answered question or decision-candidate is a settled decision the round just folded —
  # the callout must not survive it, or the next wake reads the same tick as fresh operator
  # input and reopens forever, and finalize refuses a document still carrying the candidate
  _meta, landed = _fm.parse(text)
  stripped = _body.strip_answered_questions(landed)
  return text if stripped == landed else text[: len(text) - len(landed)] + stripped


def _read_lf(path: Path) -> tuple[str, str]:
  """
  Read a file as LF text.

  Args:
    path: The file.

  Returns:
    The text, and the file's own line ending.

  Raises:
    OSError: When the file cannot be read.
  """
  return _atomic_io.to_lf(_atomic_io.read_text(path))


def list_known(document: Path, names: Iterable[str]) -> list[str]:
  """
  Pick the names that are names of the document's parts.

  Args:
    document: The document under review.
    names: The file names.

  Returns:
    The names one part of the document bears, in the given order.
  """
  # guard: only a typed document of a spec catalog has parts
  if not _spec_doc.is_typed_document(document):
    return []
  parts = [ _parts.fold_name(part.name) for part in _parts.list_parts(document) ]
  return [ name for name in names if parts.count(_parts.fold_name(name)) == 1 ]


def fix_links(body: str, folder: PurePosixPath, places: Mapping[str, str]) -> str:
  """
  Point a returned text's links to returned files at the places those files take.

  Guarantees:
    - A `result/` link to a file without a given place stays as written.

  Args:
    body: The returned text.
    folder: The folder the text's own file lies in, relative to the document's folder.
    places: The place of each returned file relative to the document's folder.

  Returns:
    The text with each `result/<file>` link to one of those files spelled from the folder.
  """

  # Contract:
  # A `result/` link to a file that `places` does not name stays as written, for the caller to resolve.

  def _swap(match: re.Match[str]) -> str:
    place = places.get(match[_NAME])
    return match[0] if place is None else f"{match[_OPEN]}{os.path.relpath(place, folder).replace(os.sep, '/')}"
  return RESULT_LINK_RE.sub(_swap, body)


def list_new(document: Path, body: str) -> dict[str, str]:
  """
  List the parts a returned document names in its list of parts although no file lies there yet.

  Guarantees:
    - A place answered lies inside the document's own folder and holds no file yet.

  Args:
    document: The document under review.
    body: The returned body.

  Returns:
    The place of each such part relative to the document's folder, mapped to its title.
  """

  # Contract:
  # A place answered lies inside the document's own folder and holds no file yet, so writing there overwrites
  # nothing.

  # guard: only a typed document that is the note of its own folder has parts
  if not _spec_doc.is_typed_document(document) or document.stem != document.parent.name:
    return {}
  held = ( document, *_parts.list_parts(document) )
  taken = { _HISTORY_STEM, *( _parts.fold_name(path.stem).casefold() for path in held ) }
  found: dict[str, str] = {}

  # Domain(review.jobs):
  # # A part listed by the author comes into being
  # The author of a split document adds a part by adding its line to the document's list of parts. A listed part that
  # has no file yet gets one, with a heading taken from its line, unless the author returned the file itself. Nothing
  # is made outside the document's own folder or over a file that already lies there. A name already borne by the
  # document, one of its parts or its history makes nothing either.

  # one line of the list names one part, by its first link
  for start, end, title in _parser.split_h1_sections(body):
    if title.strip() != _PARTS_TITLE:
      continue
    for match in _PART_LINE_RE.finditer(_parser.strip_code_fences(body[start:end])):
      place = PurePosixPath(unquote(match["place"]))
      is_own = place.name == str(place) or place.parts == ( place.stem, place.name )

      # guard: a part is a markdown file of the document's folder, or the note of its own folder there
      if place.suffix != _MD_SUFFIX or not is_own or _parts.fold_name(place.stem).casefold() in taken:
        continue

      # guard: whatever lies at the place already is not this landing's to make
      if (document.parent / place).exists():
        continue
      taken.add(_parts.fold_name(place.stem).casefold())
      found[str(place)] = match[_TITLE]
  return found


def build_new(document: Path, title: str) -> bytes:
  """
  Build the file of a part the author listed and did not write.

  Args:
    document: The document under review.
    title: The part's title in the document's list.

  Returns:
    The file's bytes: the part's owner, the mark of a changed part and its heading.
  """
  return _parts.mark_changed(_spec_doc.name_owner(f"# {title}\n", document.name)).encode("utf-8")


def find_places(document: Path, names: Iterable[str], result_dir: Path) -> dict[str, str]:
  """
  Find where the returned files that are parts of the document belong.

  Guarantees:
    - A file that names an owner outside this document is refused, never placed.

  Args:
    document: The document under review.
    names: The names of the returned files, the document's own left out.
    result_dir: The job's folder that holds them.

  Returns:
    Each part's name mapped to its place relative to the document's folder; a name that is no part yet is there only
    when its file names one of the document's parts with a folder of its own as its owner.

  Raises:
    PayloadError: When a name fits two parts of the document, or a file names an owner that is neither the document
      nor a part of it.
    OSError: When a returned file cannot be read.
  """

  # Contract:
  # A returned file whose owner is neither the document nor one of its parts raises `PayloadError`: a job NEVER
  # writes into another document.

  # Domain(review.dispatch):
  # # A returned file of a split document lands inside that document
  # A writer returns parts of a split document by their file names, and each one lands where that part already lies.
  # A new part that names another part with a folder of its own as its owner goes into that folder. A job writes
  # into its own document only: a returned file that names an owner outside it refuses the answer. So does a name
  # that two parts of the document share, because the name alone does not say which one is meant.

  # guard: only a typed document of a spec catalog has parts
  if not _spec_doc.is_typed_document(document):
    return {}
  parts = _parts.list_parts(document)
  places: dict[str, str] = {}
  for name in names:
    # guard: a file that is not markdown is an attachment
    if not name.endswith(_MD_SUFFIX):
      continue
    found = [ part for part in parts if _parts.fold_name(part.name) == _parts.fold_name(name) ]

    # guard: the name alone does not say which of the two is meant
    if len(found) > 1:
      raise PayloadError(f"the document has more than one part named {name!r}")
    owner = _parts.fold_name(_spec_doc.read_owner(result_dir / name))

    # guard: a file of another document is not this job's to write
    if owner and owner != _parts.fold_name(document.name) and all(
        _parts.fold_name(part.name) != owner for part in parts):
      raise PayloadError(f"{name!r} belongs to {owner!r}, which is not this document")

    # a new part of a part goes into that part's folder
    if not found and owner != _parts.fold_name(document.name):
      found = [ part.parent / name for part in parts
                if _parts.fold_name(part.name) == owner and part.stem == part.parent.name ]
    if found:
      places[name] = found[0].relative_to(document.parent).as_posix()
  return places


def list_answered(document: Path, returned: Collection[str]) -> list[str]:
  """
  List the parts a main writer did not return although the operator answered a question there.

  Args:
    document: The document under review.
    returned: The places of the parts the writer returned.

  Returns:
    The places of those parts relative to the document's folder.

  Raises:
    OSError: When a part cannot be read.
  """
  places = { part.relative_to(document.parent).as_posix(): part for part in _parts.list_parts(document) }
  return [ place for place, part in places.items() if place not in returned
           and strip_answered(text := _read_lf(part)[0]) != text ]


def list_owned(document: Path, tag: str, returned: Collection[str]) -> list[str]:
  """
  List the parts that hold a section writer's section although its new answer brings nothing for them.

  Args:
    document: The document under review.
    tag: The ownership tag line of the section.
    returned: The places of the parts the writer returned.

  Returns:
    The places of those parts relative to the document's folder.

  Raises:
    OSError: When a part cannot be read.
  """
  places = { part.relative_to(document.parent).as_posix(): part for part in _parts.list_parts(document) }
  return [ place for place, part in places.items()
           if place not in returned and tag in _read_lf(part)[0].splitlines() ]


def list_stale(repo: Path, document: Path, dispatch_head: str | None) -> set[str]:
  """
  List the parts the operator committed to after the main writer was asked.

  Guarantees:
    - A history or settings that cannot be read are an error, never an answer that no part is stale.

  Args:
    repo: The repository root.
    document: The document under review.
    dispatch_head: The repository's newest commit at that moment, or None when none was recorded.

  Returns:
    The places of those parts relative to the document's folder.

  Raises:
    ValueError: When the settings naming the system's authors, or a part's history, cannot be read.
  """

  # Contract:
  # When the history or the settings cannot be read the call raises `ValueError`; it NEVER answers that no part is
  # stale.

  parts = _parts.list_parts(document)

  # guard: nothing recorded, or nothing to judge
  if not dispatch_head or not parts:
    return set()

  # Domain(review.jobs):
  # # The operator wins over a writer's answer part by part
  # A document split into parts is written as one, yet the operator's change made while the writer worked takes away
  # the writer's answer only for the file the operator changed. That file keeps the operator's text; everything else
  # the writer returned lands. The writer is then asked again and finishes that file on top of what has landed.

  # a commit counts when neither the review system nor its bookkeeping made it
  try:
    emails = _coordinator_dispatch.collect_bot_emails(
        _coordinator_dispatch.load_settings(_core_settings.query_settings_root_for(document)))
    edited: set[str] = set()
    for email, body, names in _git_ops.read_changes(repo, [ document.parent ], dispatch_head):
      marks = [ mark.lower() for mark in _git_ops.parse_trailer_values(body, Trailer.WATCH) ]
      if not _coordinator_dispatch.is_bot_email(email, emails) and Trailer.WATCH_SKIP not in marks:
        edited.update(_parts.fold_name(name) for name in names)
    stale = { part.relative_to(document.parent).as_posix() for part in parts
              if _parts.fold_name(part.relative_to(repo).as_posix()) in edited }
  except (GitOpsError, RuntimeError, OSError) as error:
    raise ValueError(f"whether the operator changed a part after the dispatch cannot be told: {error}") from error
  return stale


def find_deleted(repo: Path, document: Path, dispatch_head: str | None) -> dict[str, str]:
  """
  Find the parts whose file was taken away after the main writer was asked.

  Args:
    repo: The repository root.
    document: The document under review.
    dispatch_head: The repository's newest commit at that moment, or None when none was recorded.

  Returns:
    The place of each such part relative to the document's folder, by its file name as `fold_name` spells it; a file
    that only moved is not among them.

  Raises:
    ValueError: When the history cannot be read.
  """

  # Domain(review.jobs):
  # # A part the operator deleted stays deleted
  # A writer that was asked before the operator deleted a part does not know about the deletion. What it returns for
  # that part is not taken, and a line of the list that still names the part makes no new file. The writer is asked
  # again and takes the line out.

  # guard: nothing recorded, or a document that has no parts by its form
  if not dispatch_head or document.stem != document.parent.name or not _spec_doc.is_typed_document(document):
    return {}
  folder = document.parent.relative_to(repo).as_posix()
  try:
    gone = [ name for name in _git_ops.list_deleted(repo, document.parent, dispatch_head)
             if name.endswith(_MD_SUFFIX) ]
  except (GitOpsError, OSError) as error:
    raise ValueError(f"whether a part was deleted after the dispatch cannot be told: {error}") from error
  standing = { _parts.fold_name(part.name) for part in _parts.list_parts(document) }
  return { name: str(PurePosixPath(path).relative_to(folder)) for path in gone
           if ( name := _parts.fold_name(PurePosixPath(path).name) ) not in standing }


def mark_handed(document: Path, place: str) -> bytes | None:
  """
  Build a part marked as changed, with nothing else of it touched.

  Args:
    document: The document under review.
    place: The part's place relative to the document's folder.

  Returns:
    The part's bytes with the mark; None when no file lies there or it carries the mark already.

  Raises:
    OSError: When the part cannot be read.
  """
  part = document.parent / place

  # guard: a part that is gone or marked needs nothing
  if not part.is_file():
    return None
  text, ending = _read_lf(part)
  marked = _parts.mark_changed(text)
  return None if marked == text else _atomic_io.restore_ending(marked, ending).encode("utf-8")


def compose(
    document: Path, place: str, source: Path | None, *, places: Mapping[str, str],
    section: tuple[str, tuple[str, str], str | None] | None = None,
) -> bytes | None:
  """
  Build what a part becomes once a writer's answer is in it.

  Guarantees:
    - A part the answer leaves as it is gives no bytes and gets no mark of change.
    - An existing part keeps its own frontmatter; only the returned body lands.

  Args:
    document: The document under review.
    place: The part's place relative to the document's folder, whether or not a file lies there.
    source: The returned file; None when the writer returned nothing for the part and only its answered questions go.
    places: The place of each file returned with it, relative to the document's folder.
    section: For a section writer, the heading and tag lines its text goes under, the expert and section that own
      them, and the position of a new section; None for a main writer.

  Returns:
    The part's new bytes, marked as changed; None when the answer changes nothing.

  Raises:
    OSError: When a file cannot be read.
  """

  # Contract:
  # None means the answer leaves the part as it is: the caller writes nothing, and the part is not marked as changed.

  # Contract:
  # An existing part keeps its own frontmatter: only the returned body lands in it.

  # Domain(review.dispatch):
  # # A returned part lands the way the document does
  # What a writer returns for an existing part is grafted onto the part as it stands now, and the part keeps its own
  # frontmatter. A part the answer leaves as it was stays byte for byte and does not count as changed. A new part
  # lands as returned and is given an owner that leads to the document. A section writer's text goes under its own
  # section in the part. When its new answer has nothing for a part that holds its earlier section, the whole section
  # leaves the part, so no empty heading stays behind.

  part = document.parent / place
  returned = "" if source is None else fix_links(
      _atomic_io.read_text(source).replace("\r\n", "\n"), PurePosixPath(place).parent, places)

  # a new part lands as returned, and always names an owner that finds it: the document, or the part whose folder it
  # lies in
  if not part.is_file():
    folder = part.parent.parent if part.stem == part.parent.name else part.parent
    return _parts.mark_changed(_spec_doc.name_owner(
        returned, document.name, known = () if folder == document.parent else ( f"{folder.name}{_MD_SUFFIX}", ),
    )).encode("utf-8")
  text, ending = _read_lf(part)
  answer = _fm.parse(returned)[1]

  # what the writer did not touch stays byte for byte
  if source is None and section is None:
    new = strip_answered(text)
  elif section is None:
    new = strip_answered(text) if answer.strip() == _fm.parse(text)[1].strip() \
        else graft(text, answer, ending = ending)
  else:
    head, owner, position = section
    stripped = answer.strip("\n")
    body = _fm.parse(text)[1]

    # a part the writer returned nothing for loses the earlier section whole, so no bare heading stays in it
    new = text[: len(text) - len(body)] + _body.strip_sections_by_id(body, { owner[1] }) if source is None \
        else graft(text, f"{head}\n{stripped}\n" if stripped else head, ending = ending, owner = owner,
                   position = position)
  if new == text:
    return None
  return _atomic_io.restore_ending(_parts.mark_changed(new), ending).encode("utf-8")
