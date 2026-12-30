"""
`land-result` — the specs-side collector for one finished expert job.

A launch-checkbox job never writes into the spec catalog itself: it returns its result
document as the FIRST entry of `response.json`'s `result` array and every attachment after
it, and this worker puts them in place. The document lands at the target path the caller
names, alone when it has no other file. The first attachment turns it into a folder whose note it is,
every link in the catalog following in the same commit, and every attachment lands in that folder: a
non-markdown one of `test-report.md` in the folder of the build whose `#### build <k>` entry first
links the file, else of the newest entry, a part of the document at the part's own place, any other right
beside the document. A report journal with a build's entry takes its folder without any attachment, and
each build's entry lands in a file of its own there. The document's
`result/<file>` links are rewritten to the paths the attachments take; and the whole set is committed
under this worker's own bot identity with an explicit pathspec, because the checkout's index is shared
with the operator and with every other routine.

A landing ends in one of three results: `landed` when files were written and committed, `empty` when
the job had nothing to deliver, and `refused` — with a one-line reason — when a delivery was declared
but this worker will not make it. A job that ended in error against a report journal lands its files
like a successful one. A report journal keeps its own `spec_role` frontmatter, else keeps the on-disk copy's, else
gains a seed's when its folder-note is beside it; with none of these, it lands as the job returned it.

A job whose document belongs outside its own asset folder, inside the spec catalog, names a foreign target; the
coordinator lands such a cascade fold through the `--target` call. A `--target` landing that ends `landed` or
`empty` also retires the job bundle, freeing its dedup key; a `refused` one leaves the bundle for diagnostics.

`gate_tick.py` calls this on a job's `DONE`, before the coordinator opens review with the
review system's `submit` verb — so the document the coordinator submits is already tracked.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path, PurePath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import attachment_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folder_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_folders  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import report_builds  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import seed_doc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import SiblingDoc, SpecKey  # noqa: E402



# Job-bundle layout, mirrored file-wise from `lazycortex-core`'s runtime rather than imported
# across the plugin boundary (`dev.plugin-boundaries.md` § 2a).
_RESPONSE_FILE = "response.json"
_REQUEST_FILE = "request.json"
_RESULT_DIR = "result"
_RESULT_PREFIX = "result/"

# The dispatch payload key naming the document a job writes, repo-relative. The coordinator puts
# it there at dispatch; it is the only thing that says where a job's document belongs.
_TARGET_DOC_KEY = "target_doc"

# Response-envelope tokens this worker reads, mirrored the same way.
_OUTCOME_KEY = "outcome"
_OUTCOME_EDITED = "edited"
_OUTCOME_ERROR = "error"
_OUTCOME_DEFERRED = "deferred"
_OUTCOME_SEPARATOR = ","
_RESULT_KEY = "result"
_PATH_KEY = "path"

# Bot identity for this worker's own commits.
_LAND_AUTHOR_NAME = "lazy-spec.land-result"
LAND_AUTHOR_EMAIL = "lazy-spec.land-result@bot.invalid"

# The markdown suffix `_is_spec_document` recognizes, matched case-insensitively.
_MD_SUFFIX = ".md"

# This worker's own result-dict keys.
_ACTION_KEY = "action"
_ACTION_LANDED = "landed"
_ACTION_EMPTY = "empty"
_ACTION_REFUSED = "refused"
_LANDED_KEY = "landed"
_REASON_KEY = "reason"

# The `attachment-place` verb's input and output keys.
_DOCUMENT_KEY = "document"
_BODY_KEY = "body"
_NAMES_KEY = "names"
_LABEL_KEY = "label"
_DOCUMENT_PATH_KEY = "path"
_PLACES_KEY = "places"

# The report journals: documents that record every run, a failed one included.
_JOURNAL_DOCS = frozenset({ SiblingDoc.CODE_REPORT, SiblingDoc.TEST_REPORT })


class LandResultError(Exception):
  """
  A response payload this worker refuses to land.

  Raised whenever a response, or one of the files it declares, cannot be landed as declared.
  The caller turns it into a `refused` landing: nothing is written for it and the gate tick
  halts the asset.
  """


def _entry_path(entry: object) -> str:
  """
  Read one `result` array member's path.

  Args:
    entry: One `result` member — `{"path": "result/<file>"}` or the bare path string.

  Returns:
    The entry's declared path, verbatim.

  Raises:
    LandResultError: If the entry resolves to anything but a string.
  """
  path = entry.get(_PATH_KEY) if isinstance(entry, dict) else entry

  # guard: an entry that resolves to anything but a path string names no file
  if not isinstance(path, str):
    raise LandResultError(f"result entry carries no path: {entry!r}")
  return path


def _basename(entry: object) -> str:
  """
  Resolve one `result` entry to the bare filename it keeps wherever the landing places it.

  Args:
    entry: One `result` array member.

  Returns:
    The entry's basename.

  Raises:
    LandResultError: If the entry points outside `result/` or is not a plain filename.
  """

  # Domain(spec.lifecycle):
  # # A returned file names a neighbour, never a location
  # What an expert returns alongside its document is only ever a file NAME: where the file ends
  # up is the collector's decision, taken from where the document lands, never the expert's. An
  # entry carrying any location of its own — a directory, a parent hop, a path outside the job's
  # own output directory — claims a placement it has no standing to claim, so the whole landing
  # is refused rather than honoured, and the job stays undelivered for the operator to see.

  path = _entry_path(entry)

  # guard: a returned file lives under the job's own result/ dir and nowhere else
  if not path.startswith(_RESULT_PREFIX):
    raise LandResultError(f"result path outside result/: {path!r}")
  name = path[len(_RESULT_PREFIX):]

  # guard: the basename is a plain filename — no separator, no parent hop, never empty
  if not name or "/" in name or "\\" in name or name in {".", ".."}:
    raise LandResultError(f"result basename is not a plain filename: {path!r}")
  return name


def _is_spec_document(path: Path) -> bool:
  """
  Report whether `path` is an existing markdown note carrying a spec catalog's role marker.

  Args:
    path: Absolute path of the destination an attachment would take.

  Returns:
    `True` when the file exists, is markdown, and its frontmatter carries `spec_role`;
    `False` for every other path, including one that cannot be read.
  """
  # guard: only an existing markdown file can carry the frontmatter that marks a spec note
  if path.suffix.lower() != _MD_SUFFIX or not path.is_file():
    return False
  try:
    values, _ = flip_gate.parse_frontmatter(path.read_text(encoding = "utf-8"))
  # waiver: an unreadable neighbour is simply not a spec note — the landing is not this
  # helper's to refuse over an IO error it cannot attribute
  except (OSError, UnicodeDecodeError):
    return False
  return SpecKey.ROLE in values


def _require_entry_lands(source: Path, dest: Path | None, document: Path) -> None:
  """
  Refuse one `result` entry whose bundle file, or whose destination, makes it unsafe to write.

  Args:
    source: The entry's file inside the job bundle's `result/` directory.
    dest: The path the entry would take, beside the document or in one of its attachment
      folders, or `None` for the job's own result document, whose destination is the target
      the caller named.
    document: The target path the job's result document takes.

  Raises:
    LandResultError: When the bundle file is a symlink or absent, or when the destination is a
      symlink, sits in a symlinked attachment folder, is the result document itself, or is a
      spec catalog's own note.
  """

  # Domain(spec.lifecycle):
  # # A landing overwrites its own kind, never someone else's document
  # A response's entries are files the collector writes into a folder full of documents it did
  # not write. Re-landing an attachment the same expert produced before is the ordinary regenerate
  # case and overwrites freely. Everything else is off limits: the job's own result document is
  # the round's output and is never an attachment's destination, and a canonical or status note of
  # the catalog belongs to the ladder this collector only delivers into. A symlink is refused on
  # both sides — inside the bundle before it is read, and at the destination before it is written
  # — because what it names is somewhere else whatever it resolves to, and the containment the
  # entry passed was only ever about the name.

  # guard: a symlink names a file outside the bundle whatever it resolves to
  if source.is_symlink():
    raise LandResultError(f"result entry is a symlink: {source.name!r}")

  # guard: the response declared a file the writer never wrote — a malformed response
  if not source.is_file():
    raise LandResultError(f"result entry declared but not delivered: {source.name!r}")

  # guard: a document's own folder that is a symlink puts the document and its files wherever it points
  if document.parent.name == document.stem and document.parent.is_symlink():
    raise LandResultError(f"the document's folder is a symlink: {document.parent.name!r}")

  # guard: the result document's own destination is the caller's target, already checked
  if dest is None:
    return

  # guard: the document an attachment rides with is never the file it overwrites
  if dest == document:
    raise LandResultError(f"attachment would overwrite the result document: {source.name!r}")

  # guard: writing through a symlinked destination puts the bytes wherever it points
  if dest.is_symlink():
    raise LandResultError(f"attachment destination is a symlink: {source.name!r}")

  # guard: a symlinked attachment folder puts the bytes wherever it points, just as a symlinked file does
  if any(( document.parent / folder ).is_symlink() for folder in dest.relative_to(document.parent).parents[:-1]):
    raise LandResultError(f"attachment folder is a symlink: {source.name!r}")

  # guard: a canonical or status note of the catalog is nobody's attachment destination
  if _is_spec_document(dest):
    raise LandResultError(f"attachment would overwrite a spec document: {source.name!r}")


def _read_response(job_dir: Path) -> dict | None:
  """
  Read one finished job's response envelope.

  Args:
    job_dir: The job-bundle directory.

  Returns:
    The parsed `response.json` object, or `None` when the file is absent, unreadable, or holds
    anything but a JSON object.
  """
  try:
    response = json.loads((job_dir / _RESPONSE_FILE).read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError):
    return None
  return response if isinstance(response, dict) else None


def _declared_entries(response: dict | None) -> list[object]:
  """
  Read the `result` entries a response declares.

  Args:
    response: The parsed response envelope, or `None` when there is none.

  Returns:
    The response's `result` array; empty when there is no response or it declares no array.
  """
  entries = response.get(_RESULT_KEY) if response is not None else None
  return entries if isinstance(entries, list) else []


def _select_entries(job_dir: Path, target_doc: Path) -> list[object]:
  """
  Select the `result` entries one finished job's outcome entitles it to land.

  Notes:
    - An outcome read as an edit, with no `error` or `deferred` token, whose tokens are not exactly `edited` is
      reported on stderr in one line naming it.

  Args:
    job_dir: The job-bundle directory.
    target_doc: The path the job's result document takes.

  Returns:
    The response's `result` array when the outcome names at least one word and none of its tokens is `error` or
    `deferred`, and when a token is `error` against a report journal; empty when the response declares no files,
    when the tokens include `deferred` without `error`, or when they include `error` against any other document.

  Raises:
    LandResultError: If the response is unreadable, or declares files under an outcome naming no word.
  """

  # Domain(spec.lifecycle):
  # # What a job's outcome entitles it to deliver
  # A job delivers files by saying it finished its edit. A job that says it failed delivers
  # nothing, with one exception: a report journal records every run, the failed one included, so
  # the journal of a failed run is delivered like any other and the operator reads the failure
  # where the successes are. A job that deferred its work, or declared no files, delivers
  # nothing and that is an ordinary ending. A job that declares files under any named word other
  # than `error` and `deferred` is delivered as a finished edit. The off-protocol word is noted
  # where the operator can see it, and the delivery still has to name its own document first. A
  # job that declares files without naming any word at all has broken the response envelope:
  # that is a failure of the delivery, reported as one, never an empty ending. An outcome may
  # name several words at once; it is read as that set of words, and a failure among them
  # outweighs a deferral, so a failed run's journal is still delivered.

  response = _read_response(job_dir)

  # guard: a finished job with no readable response cannot say what it delivered
  if response is None:
    raise LandResultError(f"unreadable {_RESPONSE_FILE}")
  entries = _declared_entries(response)
  outcome = response.get(_OUTCOME_KEY)

  # the outcome is a comma-separated token list: each part stripped, blank parts dropped, a non-string has none
  tokens = { token.strip() for token in outcome.split(_OUTCOME_SEPARATOR) if token.strip() } \
      if isinstance(outcome, str) else set()

  # guard: nothing declared — an ordinary empty ending
  if not entries:
    return []

  # a failed job lands only the journal that records the failure; a failure outweighs a deferral
  if _OUTCOME_ERROR in tokens:
    return entries if target_doc.name in _JOURNAL_DOCS else []

  # a job that deliberately did not do its work delivers nothing — an ordinary empty ending
  if _OUTCOME_DEFERRED in tokens:
    return []

  # guard: files declared under no named word at all are a broken envelope, never an edit
  if not tokens:
    raise LandResultError(
        f"outcome {outcome!r} names no word, yet the response declares {len(entries)} result file(s)")

  # Decision: land an off-protocol word as an edit, not refuse it — the word is the writer's choice, not a verdict
  # on the work, and every landed document still goes to the operator's review before anything closes, so an
  # unexpected word never lets an unchecked result through.

  # any other word lands as an edit; one that is not the success value is noted, never refused
  if tokens != { _OUTCOME_EDITED }:
    sys.stderr.write(
        f"land-result: {job_dir.name}: outcome {outcome!r} is not {_OUTCOME_EDITED!r}; read as an edit\n")
  return entries


def _refuse_landing(job_dir: Path, reason: str) -> dict:
  """
  Report one landing this worker refuses, on stderr and as its result.

  Args:
    job_dir: The job-bundle directory, named in the log line.
    reason: One line saying why nothing was landed.

  Returns:
    `{"action": "refused", "landed": [], "reason": <reason>}`.
  """
  sys.stderr.write(f"land-result: {job_dir.name}: {reason}\n")
  return { _ACTION_KEY: _ACTION_REFUSED, _LANDED_KEY: [], _REASON_KEY: reason }


def _is_inside(path: Path, root: Path) -> bool:
  """
  Report whether `path` resolves to somewhere at or under `root`.

  Args:
    path: The candidate path, already resolved.
    root: The directory the candidate must not escape.

  Returns:
    `True` when `path` lies at or under `root`; `False` otherwise.
  """
  return path.is_relative_to(root.resolve())


def find_document_target(job_dir: Path, asset_dir: Path) -> Path | None:
  """
  Name the path one dispatched job's result document takes, as the dispatch declared it.

  Guarantees:
    - A returned target always lies inside `asset_dir`, whatever path the dispatch spelled, and a release is held to
      this exactly as any other asset; anything else yields `None`.
    - A dispatch that names a lone file whose document has since taken its own folder yields the folder's note.

  Notes:
    - Writes one line to stderr saying why when the dispatch names no usable target.

  Args:
    job_dir: The job-bundle directory.
    asset_dir: The asset folder the job's document must land in.

  Returns:
    The repo-root-resolved `target_doc` the dispatch payload declared, or the note of the document's folder when the
    lone file it names has moved there; `None` when the payload is unreadable, declares no `target_doc`, or names a
    path outside `asset_dir`.

  Raises:
    OSError: If git or a file of the catalog cannot be read.
  """

  # Contract:
  # A job's `target_doc` is accepted only when it resolves inside the job's own asset folder, for a release
  # exactly as for any other asset; anything else yields no target. Callers MUST NEVER receive a target
  # outside the asset folder.

  # Contract:
  # A dispatch that names a lone file whose document has since taken its own folder MUST yield the folder's
  # note.

  target, reason = _resolve_target(job_dir, asset_dir)

  # the caller only learns there is no usable target, so the reason goes to the log
  if target is None:
    sys.stderr.write(f"land-result: {job_dir.name}: {reason}\n")
  return target


def find_foreign_target(job_dir: Path, asset_dir: Path) -> Path | None:
  """
  Name the catalog path a dispatched job's document takes when it lies outside the job's own asset folder.

  Guarantees:
    - A returned target always lies outside `asset_dir` and inside the spec content root; else `None`.

  Args:
    job_dir: The job-bundle directory.
    asset_dir: The asset folder the job was dispatched from.

  Returns:
    The repo-root-resolved `target_doc` when it lies outside `asset_dir` but inside the spec catalog; `None` when
    the payload is unreadable, declares no `target_doc`, or names a path inside `asset_dir` or outside the catalog.
  """

  # Contract:
  # A job's `target_doc` is returned only when it resolves outside the job's own asset folder and inside the spec
  # content root; a target inside the asset folder, outside the content root, or none at all yields no target.

  # guard: a dispatch payload that cannot be read names no target at all
  try:
    request = json.loads((job_dir / _REQUEST_FILE).read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError):
    return None
  raw = request.get(_TARGET_DOC_KEY) if isinstance(request, dict) else None

  # guard: a job that declared no target names nothing
  if not isinstance(raw, str) or not raw:
    return None

  # the declared path, resolved the same way the landing resolves it
  repo = flip_gate.repo_root(asset_dir)
  target = (repo / raw).resolve()

  # only a path past the asset folder yet inside the catalog is a foreign catalog target
  if _is_inside(target, asset_dir) or not _is_inside(target, spec_paths.spec_content_root(repo)):
    return None
  return target


def _resolve_target(job_dir: Path, asset_dir: Path) -> tuple[Path | None, str]:
  """
  Resolve the path one dispatched job's result document takes, with the reason when there is none.

  Args:
    job_dir: The job-bundle directory.
    asset_dir: The asset folder the job's document must land in.

  Returns:
    The repo-root-resolved `target_doc`, or the note of the document's folder when the lone file it names has moved
    there, and an empty reason; `None` and one line saying why the dispatch names no usable target.

  Raises:
    OSError: If git or a file of the catalog cannot be read.
  """

  # Domain(spec.lifecycle):
  # # Where a document belongs travels with the job, not with what came back
  # A job is dispatched to write one named document, and that name is settled when the job is
  # created, by the side that knows the ladder. What comes back is only content: an expert
  # returning a file under some other name has misunderstood its job, not relocated it, and no
  # mapping from the step's label to a filename could stand in for the dispatch's own statement
  # anyway. That statement places a document only inside the job's own asset folder. A document
  # that belongs to another asset, as a cascade fold's does, is not placed from the dispatch's
  # statement: the coordinator names the target itself, inside the catalog, and the landing then
  # spends the job. A job that never said where its document goes has nowhere to put it and stays
  # undelivered.

  # guard: a dispatch payload that cannot be read names no target at all
  try:
    request = json.loads((job_dir / _REQUEST_FILE).read_text(encoding = "utf-8"))
  except (OSError, json.JSONDecodeError) as error:
    return None, f"unreadable {_REQUEST_FILE}: {error}"
  raw = request.get(_TARGET_DOC_KEY) if isinstance(request, dict) else None

  # guard: a job that declared no target has nowhere to put its document
  if not isinstance(raw, str) or not raw:
    return None, f"dispatch declares no {_TARGET_DOC_KEY!r}"

  # the declared path is repo-relative; resolving it collapses any parent hop before the
  # containment check below, which is what actually decides whether it may be written
  target = doc_paths.current((flip_gate.repo_root(asset_dir) / raw).resolve())

  # guard: a job's document belongs in its own asset folder and nowhere else
  if not _is_inside(target, asset_dir):
    return None, f"{_TARGET_DOC_KEY} {raw!r} is outside {asset_dir.name}"
  return target, ""


def place_attachments(owner: str, body: str, names: list[str]) -> dict[str, tuple[str, int | None]]:
  """
  Decide where each attachment of a returned document sits inside the document's own folder.

  Args:
    owner: The filename the document lands under.
    body: The document text as the expert returned it.
    names: The attachment filenames the response delivered.

  Returns:
    Each name mapped to its path relative to the document's own folder and the build entry that placed it, None when
    no build did.
  """

  # Domain(spec.lifecycle):
  # # An attachment goes where the entry that shows it lives
  # A picture of a test report belongs to the build whose entry first links it, or to the newest entry when nothing
  # links it, so a picture always lands with the run that took it.

  lines = body.split("\n")
  links = attachment_folders.find_links(lines)
  newest = next(( build for build in attachment_folders.entry_builds(lines) if build is not None ), None)
  places: dict[str, tuple[str, int | None]] = {}
  for name in names:
    # guard: a markdown attachment is a document and belongs to no one build
    if not attachment_folders.is_foldable(name):
      places[name] = ( name, None )
      continue

    # the entry of the first link to the file decides, the newest entry when nothing links it
    linking = [ build for target, build in links if target in { f"{_RESULT_PREFIX}{name}", name } ]
    build = linking[0] if linking else newest
    places[name] = ( attachment_folders.place_of(owner, name, build), build )
  return places


def _split_section(name: str, known: Collection[str]) -> tuple[str, str]:
  """
  Split a link to a returned file into the file and the section it names.

  Args:
    name: The link target without the bundle prefix.
    known: The names of the returned files.

  Returns:
    The file's name and the `#section` tail, empty when the link names none; a returned file whose own name holds a
    `#` is never cut.
  """
  # guard: the whole target is a returned file's name
  if name in known:
    return name, ""
  file, mark, section = name.partition("#")
  return file, f"{mark}{section}"


def fix_links(body: str, places: dict[str, tuple[str, int | None]], label: str) -> str:
  """
  Rewrite the document's links to its attachments to the paths the attachments take.

  Covers every shape a writer spells a link in: an inline link, a titled inline link, a reference definition, and an
  HTML `src` attribute. A `result/<file>` target names a file the job returned; a bare `<file>` target names a
  neighbour, and it is rewritten only on a line of the build entry the file landed under.

  Notes:
    - Never raises and never drops a link: a mismatch between the links and the delivered files is reported on
      stderr and the landing continues.

  Args:
    body: The document text as the expert returned it.
    places: Each delivered attachment's path relative to the document's folder and its build, as
      `place_attachments` decides them.
    label: The whole prefix each stderr line opens with; a line reads `<label>: ...`. A landing passes
      `land-result: <job>`.

  Returns:
    The document text with every link to a delivered attachment pointing at the place it takes.
  """
  linked: set[str] = set()

  # one link target: a returned file always rewrites, a neighbour only within the entry its file landed under
  def _target(target: str, build: int | None) -> str | None:
    if target.startswith(_RESULT_PREFIX):
      name, section = _split_section(target[len(_RESULT_PREFIX):], places)
      linked.add(name)

      # a link to a file this response never delivered is reported, and the link still rewrites to the bare name
      if name not in places:
        sys.stderr.write(f"{label}: link to missing neighbour {name!r}\n")
        return f"{name}{section}"
      return f"{places[name][0]}{section}"

    # guard: a target naming no delivered file is someone else's link
    name, section = _split_section(target, places)
    if name not in places:
      return None
    linked.add(name)
    path, place_build = places[name]
    return f"{path}{section}" if path != name and place_build == build else None

  # every line outside a fence, code spans skipped
  lines = attachment_folders.rewrite_links(body.split("\n"), _target)

  # a file nobody references is still landed — the operator is told, the job is not failed
  for name in sorted(set(places) - linked):
    sys.stderr.write(f"{label}: attachment {name!r} is not linked from the document\n")
  return "\n".join(lines)


def _find_parts(document: Path, returned: str, names: list[str]) -> dict[str, str]:
  """
  Find which of the returned files are parts of the document.

  Args:
    document: The document as it stands.
    returned: The document's returned text.
    names: The names of the files returned with it.

  Returns:
    The name of each part mapped to its place relative to the document's folder.

  Raises:
    LandResultError: When a name fits two parts of the document.
    OSError: When a file cannot be read.
  """
  try:
    return doc_parts.find_returned(document, returned, names)
  except ValueError as error:
    raise LandResultError(str(error)) from error


def _read_returned(source: Path) -> str:
  """
  Read a markdown file the job returned.

  Args:
    source: The returned file.

  Returns:
    The file's text.

  Raises:
    LandResultError: When the file is not UTF-8 text.
    OSError: When the file cannot be read.
  """
  try:
    return spec_paths.read_text(source)
  except UnicodeDecodeError as error:
    raise LandResultError(f"result entry is not UTF-8 text: {source.name!r}") from error


def _require_part_readable(part: Path) -> None:
  """
  Refuse a landing over a file that is not text.

  Args:
    part: The landing place of a returned part, whether or not a file lies there.

  Raises:
    LandResultError: When the file at the place is not UTF-8 text.
    OSError: When the file cannot be read.
  """
  # guard: nothing lies at the place of a new part
  if not part.is_file():
    return
  try:
    spec_paths.read_text(part)
  except UnicodeDecodeError as error:
    raise LandResultError(f"the file at the place of a returned part is not UTF-8 text: {part.name!r}") from error


def _compose_part(document: Path, part: Path, returned: str, places: dict[str, tuple[str, int | None]]) -> str:
  """
  Build the text a returned part of the document lands as.

  Args:
    document: The document at its landing place.
    part: The part's landing place.
    returned: The text the job returned for the part.
    places: Each returned file's path relative to the document's folder and its build.

  Returns:
    The part's text with its links to the other returned files spelled from its own folder.

  Raises:
    OSError: When a file cannot be read.
  """
  taken = { document.name: document.name, **{ name: place for name, ( place, _build ) in places.items() } }

  # a link to a returned file names the place the file takes, one to any other file its place beside the document
  def _target(target: str, _build: int | None) -> str | None:
    if not target.startswith(_RESULT_PREFIX):
      # a plain name means the returned file, unless a file of that name lies beside the part
      name, section = _split_section(target, taken)
      if name not in taken or ( part.parent / name ).is_file():
        return None
      place = PurePath(os.path.relpath(document.parent / taken[name], part.parent)).as_posix()
      return f"{place}{section}"
    name, section = _split_section(target.removeprefix(_RESULT_PREFIX), taken)
    place = PurePath(os.path.relpath(document.parent / taken.get(name, name), part.parent)).as_posix()
    return f"{place}{section}"
  lines = attachment_folders.rewrite_links(returned.split("\n"), _target)
  return doc_parts.compose(document, part, "\n".join(lines))


def _compose_document(repo: Path, target_doc: Path, body: str) -> str:
  """
  Build the text the job's result document lands as.

  Gives a report journal the spec frontmatter every spec document carries when the job returned it without.

  Args:
    repo: The repository root.
    target_doc: The path the job's result document takes.
    body: The document text as the job returned it.

  Returns:
    `body` itself for a document that is not a report journal and for a journal whose body carries its own
    `spec_role`. For any other journal whose copy on disk carries `spec_role`, that copy's frontmatter followed by
    the body without its own frontmatter, whether or not a folder-note exists. For any other journal with a
    folder-note beside it, the body with the keys a fresh seed of the journal carries added to it, every key the
    body already has keeping its own value. Otherwise `body` itself.

  Raises:
    LandResultError: When the seed frontmatter cannot be built — no template fits the journal, or a settings file
      the seed depends on cannot be read.
  """

  # Domain(spec.lifecycle):
  # # A landed journal keeps or gains the spec keys
  # A report journal is returned whole by the job that ran, and on the first run the job writes it from nothing,
  # without the keys every spec document carries: its role, its type, its product tag, its topic pins and its icon.
  # A journal is taken as keyed by its role key alone. A journal returned with its role lands as it came. A journal
  # returned without its role, whose copy on disk carries the role, lands under the whole frontmatter of the copy on
  # disk, which replaces whatever frontmatter the job returned, so no job can strip them. A journal landing for the
  # first time beside its asset's note is seeded: the seed adds the keys a fresh seed of that journal beside that
  # note would carry, while every key the returned journal already has keeps its own value. A journal returned
  # without its role, with no copy on disk carrying the role and no note beside it to seed from, lands exactly as
  # the job returned it, whatever other keys it carries.

  values, body_end = flip_gate.parse_frontmatter(body)

  # guard: only a report journal is seeded, and one carrying its own role needs nothing
  if target_doc.name not in _JOURNAL_DOCS or SpecKey.ROLE in values:
    return body

  # a journal already on disk with the spec keys keeps its own frontmatter; one that cannot be read has none to keep
  try:
    existing = target_doc.read_text(encoding = "utf-8") if target_doc.is_file() else ""
  except (OSError, UnicodeDecodeError):
    existing = ""
  existing_values, existing_end = flip_gate.parse_frontmatter(existing)
  if SpecKey.ROLE in existing_values:
    return existing[:existing_end] + body[body_end:]

  # otherwise the journal is completed with the keys a fresh seed of it carries, its own keys kept
  try:
    return seed_doc.complete_frontmatter(repo, target_doc, body, doc_type = target_doc.stem)
  except (scaffold_asset.ScaffoldRefusal, ValueError) as error:
    raise LandResultError(f"cannot seed the frontmatter of {target_doc.name!r}: {error}") from error


def _commit(repo: Path, paths: list[str]) -> None:
  """
  Commit exactly `paths` under this worker's bot identity, repaint folded in.

  Nothing is committed when the paths hold no change.

  Args:
    repo: The repository root.
    paths: Repo-relative paths to commit; the operator's staged entries stay out of the commit.

  Raises:
    subprocess.CalledProcessError: If the commit fails.
  """
  # commit exactly what this landing wrote under the dedicated bot identity, its icon repaint folded in; a
  # byte-identical re-landing changed nothing and commits nothing
  flip_gate.commit_paths(
      repo, paths, author_name = _LAND_AUTHOR_NAME, author_email = LAND_AUTHOR_EMAIL,
      subject = f"{_LAND_AUTHOR_NAME}: land {len(paths)} file(s) for {Path(paths[0]).parent.name}",
  )


def _read_snapshot(destinations: list[Path]) -> dict[Path, bytes | None]:
  """
  Record what each destination holds before the landing writes a byte.

  Args:
    destinations: Every path the landing is about to write.

  Returns:
    Each destination mapped to its current bytes, or to `None` when nothing is there yet.
  """
  return {dest: dest.read_bytes() if dest.is_file() else None for dest in destinations}


def _query_indexed_paths(repo: Path, paths: list[str]) -> set[str]:
  """
  Select the paths the shared git index already carries.

  Args:
    repo: The repository root.
    paths: Repo-relative paths to look up.

  Returns:
    The subset of `paths` with an index entry, staged or committed.
  """
  # guard: rejects a repository root that does not exist, which has no index to carry any path
  if not repo.is_dir():
    return set()

  # one listing answers for every path at once, in the same repo-relative spelling the caller used; the names
  # are captured as bytes and decoded the way the file system spells them, so none is changed
  listing = subprocess.run(
      ["git", "ls-files", "-z", "--", *paths],
      cwd = str(repo), check = False, capture_output = True,
  )
  return {path for path in os.fsdecode(listing.stdout).split("\0") if path}


def _unstage(repo: Path, paths: list[str]) -> None:
  """
  Take exactly `paths` back out of the shared index, leaving everything else staged.

  Undoes the intent-to-add registrations a failed landing made for brand-new files. A path the index
  already carried before the landing, including one the operator staged, is never reset.

  Notes:
    - Never raises: a reset that cannot run leaves the index as it is rather than masking the
      failure the roll-back is already unwinding.

  Args:
    repo: The repository root.
    paths: Repo-relative brand-new paths the failed landing registered as intent-to-add.
  """
  # guard: an empty pathspec would reset the whole index, including what the operator parked
  if not paths:
    return

  # the landing registered these itself, so only these come back out
  subprocess.run(
      ["git", "reset", "-q", "--", *paths],
      cwd = str(repo), check = False, capture_output = True,
  )


def _restore(snapshot: dict[Path, bytes | None]) -> None:
  """
  Put every destination back to what `_read_snapshot` found there.

  Args:
    snapshot: The mapping `_read_snapshot` returned before the landing's first write.
  """
  for dest, before in snapshot.items():
    # a destination the landing itself created is removed, not left behind empty
    if before is None:
      dest.unlink(missing_ok = True)
      continue
    dest.write_bytes(before)


def _find_missing_folders(root: Path, destinations: list[Path]) -> list[Path]:
  """
  List the folders under `root` that the landing's destinations need and that do not exist yet.

  Args:
    root: The document's folder, which the landing creates on its own terms.
    destinations: Every path the landing is about to write.

  Returns:
    The missing folders, the deepest first.
  """
  missing = { folder for dest in destinations for folder in dest.parents
              if folder != root and folder.is_relative_to(root) and not folder.exists() }
  return sorted(missing, key = lambda folder: len(folder.parts), reverse = True)


def _remove_folders(folders: list[Path]) -> None:
  """
  Remove the folders a failed landing created, once they are empty again.

  Args:
    folders: The folders `_find_missing_folders` listed, the deepest first.
  """
  for folder in folders:
    # a folder something else filled in the meantime stays
    try:
      folder.rmdir()
    # waiver: a folder that is gone or not empty is left as it is; the roll-back must not mask the failure it unwinds
    except OSError:
      continue


def _settle_target(doc: Path, *, has_attachments: bool) -> tuple[Path, bool]:
  """
  Decide the path a result document lands at, and whether the document has to move there first.

  Nothing is moved or written by the call.

  Args:
    doc: The document's path as it stands, or the path the dispatch named for a new one.
    has_attachments: Whether the job returned files beside the document.

  Returns:
    The path the document lands at, and whether the document on disk has to move into its own folder first.

  Raises:
    LandResultError: When the document cannot take its folder.
    OSError: If a file of the catalog cannot be read.
  """
  is_inside = doc.stem == doc.parent.name and not ( doc.is_file() and not doc_paths.is_document(doc) )

  # guard: a document alone, or one that has its folder already, lands where it is
  if not has_attachments or is_inside:
    return ( doc if is_inside else doc_paths.new_path(doc.parent, doc.name) ), False
  inside = doc_paths.folder_path(doc.parent, doc.name)

  # guard: a new document is created in its folder right away, unless something lies at its place there
  if not doc.is_file():
    if inside.exists():
      raise LandResultError(f"{doc_folders.REASON_OCCUPIED}: {inside.name!r}")
    return inside, False

  # a lone document on disk moves; a settings file that cannot be read leaves its links unknown, so nothing moves
  try:
    doc_folders.DocumentFolders(doc.parent).plan(doc, leave_held = True)
  except ( doc_folders.DocumentFolderError, spec_paths.SettingsError, spec_paths.VaultRootError ) as error:
    raise LandResultError(str(error)) from error
  return inside, True


def land_result(job_dir: Path, target_doc: Path) -> dict:
  """
  Put one finished job's `result/` into the asset folder and commit it.

  A returned part of the document lands under the part's own frontmatter, marked as changed, and a report with build
  entries lands as its note and a file per build.

  Guarantees:
    - Writes nothing and commits nothing when the job has nothing to deliver — the response
      declares no files, the outcome's tokens include `deferred` but not `error`, or they include `error`
      against a document that is not a report journal — and reports `empty`.
    - Writes and commits none of the delivery when the landing is refused, and reports `refused` with
      a one-line reason, which the gate tick turns into a halted asset; a move into a folder made before the
      refusal stays. A landing
      is refused when `response.json` is unreadable, when the response declares files under an outcome
      that names no word, when an entry is not a plain filename under
      `result/`, when the bundle file is a symlink or absent, when the document's basename is
      not the target's, or when an attachment's destination is a symlink, lies in a symlinked
      attachment folder, is the result document, or is a spec catalog's own note, or when the document
      has to take its own folder and cannot, when the document or a returned part of it is not UTF-8 text, when a
      returned name fits two parts of the document, or when the
      frontmatter a report journal needs cannot be seeded — no template fits it, or the settings the seed depends on
      cannot be read.
    - A job whose outcome's tokens include `error` against `code-report.md` or `test-report.md` lands its
      files like one that ended with an edit.
    - A response declaring files under an outcome with at least one token, and neither `error` nor `deferred`
      among its tokens, lands like `edited`.
    - A report journal (`code-report.md` or `test-report.md`) whose returned body carries no `spec_role` frontmatter
      lands keeping the existing target's frontmatter when that carries `spec_role`. Otherwise, when the journal's
      folder-note exists beside it, it lands with the frontmatter a fresh `seed-doc` of that journal beside that note
      would carry, product resolved from the folder and `iconize_icon` paint included, merged with the returned
      body's own frontmatter keys: every key the body carries keeps its own value, and the text below its
      frontmatter is unchanged.
    - A returned body with its own `spec_role` frontmatter, any document that is not a report journal, and a journal
      whose copy on disk carries no `spec_role` and which has no folder-note beside it land as returned.
    - The landing's commit carries exactly the landed paths and their icon repaint, the document's move into its
      folder going in a commit of its own — content another writer parked in the shared index stays unpublished; a
      landing that changed no byte reports `landed` and makes no landing commit.
    - A document that receives its first attachment, or a report with a build's entry, first becomes the note of its
      own folder, in a commit of its own
      right before the landing's, with every link of the catalog to it, and every link out of it, following; the
      move changes no frontmatter value other than a link that follows it.
    - A target that names a lone file whose document has since moved into its own folder lands at that folder's
      note.
    - A move that fails is taken back whole. A write or a commit that fails after the move leaves the document in
      its folder and puts every destination back to the bytes it held before the landing — one the landing
      created is removed, and so is every folder the landing created — takes back only the intent-to-add
      registrations the landing made, so the operator's staged entries survive, and re-raises the failure.

  Notes:
    - Writes a one-line reason to stderr on every refusal.
    - Writes one line to stderr per link to a missing neighbour and per attachment no link references.
    - Writes one line to stderr when the outcome is read as an edit although its tokens are not exactly `edited`;
      the line is written when the outcome is read, before the entry checks, so it also appears for a landing
      refused later.

  Args:
    job_dir: The finished job's bundle directory.
    target_doc: The path of the job's result document in the asset folder; a document with attachments, and a report
      with a build's entry, lands as the note of its own folder.

  Returns:
    `{"action": "landed", "landed": [<repo-relative paths>]}` when files landed, a removed file's path included,
    `{"action": "empty", "landed": []}` when there was nothing to land, or
    `{"action": "refused", "landed": [], "reason": <one line>}` when the landing was refused.

  Raises:
    subprocess.CalledProcessError: If a git command of the document's move or of the landing exits non-zero.
    OSError: If a file cannot be read, moved or written, or git cannot be run.
    UnicodeDecodeError: If a file read during the landing is not UTF-8 text.
    spec_paths.SettingsError: If a settings file cannot be read during the landing.
    spec_paths.VaultRootError: If the content root cannot be resolved during the landing. Whichever of these is
      raised, a failed move has been taken back and every destination the landing wrote has been restored.
  """

  # Contract:
  # The landing's commit carries exactly the paths it wrote plus their icon repaint;
  # content staged by anyone else stays in the index, unpublished. Either every destination
  # carries the landing and the commit records it, or every destination holds what it held
  # before the call, the index holds nothing this call put there, and the failure reaches the
  # caller.

  # Contract:
  # A report journal whose returned body carries no `spec_role` frontmatter keeps the existing target's frontmatter
  # when that carries `spec_role`; otherwise, with its folder-note beside it, it gets the frontmatter a fresh seed of
  # that journal beside that note carries, merged with its own keys, each of which keeps its own value, the text
  # below
  # its frontmatter unchanged. The seeded frontmatter is the one for the product owning the journal's folder and
  # carries the type's `iconize_icon` paint, so the iconize matchers, which read `iconize_icon` and `spec_doc_type`,
  # paint the landed report. A body with its own `spec_role`, a document that is not a report journal, and a journal
  # with neither a `spec_role` copy on disk nor a folder-note beside it land as returned. A landing whose seed
  # frontmatter cannot be built is refused and writes nothing.

  # Contract:
  # A job that delivers nothing is reported `empty`; a job whose declared delivery this call will
  # not make is reported `refused`, with a one-line reason. A refusal is never reported as
  # `empty`, because the caller halts the asset on `refused` and retires the job on `empty`.

  # Contract:
  # Declared files land under any named word other than `error` and `deferred` — every outcome with at least one
  # token and neither of those two among them — exactly as under `edited`; such an outcome is never by itself a
  # reason to refuse. Declared files under an outcome that names no word — absent, empty, or not a string — are
  # refused.

  # Contract:
  # A document that receives its first attachment MUST become the note of its own folder before the landing writes
  # anything, in a commit of its own, with every link of the catalog to it, and every link out of it, following. A
  # landing that fails afterwards leaves the document in its folder. The file of a report's build that receives its
  # first attachment MUST move the same way.

  # Contract:
  # The document's move into its folder MUST change no frontmatter value other than a link that follows it.

  # Contract:
  # A target that names a lone file whose document has since moved into its own folder MUST land at that
  # folder's note, never beside the folder.

  try:
    entries = _select_entries(job_dir, target_doc)

    # guard: nothing delivered — the asset folder is left exactly as found
    if not entries:
      return {_ACTION_KEY: _ACTION_EMPTY, _LANDED_KEY: []}
    names = [_basename(entry) for entry in entries]
    source_doc = doc_paths.current(target_doc)

    # guard: the document lands where the caller said, never under a name the expert chose
    if names[0] != target_doc.name:
      raise LandResultError(f"result document {names[0]!r} is not the target {target_doc.name!r}")

    # the document's own bundle file is checked before its text decides where the attachments go
    _require_entry_lands(job_dir / _RESULT_DIR / names[0], None, source_doc)
    returned = _read_returned(job_dir / _RESULT_DIR / names[0])

    # a report with a build's entry takes its folder for the file of that build
    is_report = target_doc.name in _JOURNAL_DOCS and bool(
        report_builds.split(returned)[1] or report_builds.list_builds(source_doc))
    target_doc, is_moving = _settle_target(source_doc, has_attachments = len(names) > 1 or is_report)

    # the folder the document takes is known only now, and it must not lead anywhere else
    _require_entry_lands(job_dir / _RESULT_DIR / names[0], None, target_doc)
    parts = _find_parts(source_doc, returned, names[1:])
    places = {
        **place_attachments(target_doc.name, returned, [ name for name in names[1:] if name not in parts ]),
        **{ name: ( place, None ) for name, place in parts.items() },
    }

    # every entry is a promise about a file and a destination: check the whole list before
    # anything is written, so one bad entry lands nothing at all rather than a part
    for name in names[1:]:
      _require_entry_lands(job_dir / _RESULT_DIR / name, target_doc.parent / places[name][0], target_doc)
    returned_parts = { name: _read_returned(job_dir / _RESULT_DIR / name) for name in parts }

    # a returned part takes over the header of the file at its place, so that file has to be readable too
    for place in parts.values():
      _require_part_readable(target_doc.parent / place)
  except LandResultError as error:
    return _refuse_landing(job_dir, str(error))

  # the document text as it lands, built before anything is written so a journal that cannot be given its spec
  # keys lands nothing at all
  repo = flip_gate.repo_root(target_doc.parent)
  try:
    document = _compose_document(repo, source_doc if source_doc.is_file() else target_doc, returned)
  except LandResultError as error:
    return _refuse_landing(job_dir, str(error))

  # the document takes its own folder first, in a commit of its own
  if is_moving:
    try:
      settings_root = spec_paths.find_settings_root(source_doc.parent)
      target_doc = doc_folder_commit.settle(settings_root, source_doc, is_landing = True)

      # an attachment left beside its owner's folder goes into that folder first, and takes its own there
      if not doc_folders.has_folder(target_doc):
        target_doc = doc_folder_commit.settle(settings_root, target_doc, is_landing = True)
    except doc_folders.DocumentFolderError as error:
      return _refuse_landing(job_dir, str(error))
  destinations = [target_doc, *(target_doc.parent / places[name][0] for name in names[1:])]

  # a build's file that gets its first further file takes its folder the same way, so every link of the catalog
  # follows it
  moved: dict[Path, Path] = {}
  attached = { target_doc.parent / place: build for place, build in places.values() }
  outgrown = report_builds.list_outgrown(target_doc, attached) if is_report else []
  try:
    # every move is checked before the first one is made
    for lone in outgrown:
      doc_folders.DocumentFolders(lone.parent).plan(lone, leave_held = True)
    for lone in outgrown:
      moved[lone] = doc_folder_commit.settle(spec_paths.find_settings_root(lone.parent), lone, is_landing = True)
  except doc_folders.DocumentFolderError as error:
    return _refuse_landing(job_dir, str(error))

  # a report is laid out as its note and one file per build
  text = fix_links(document, places, f"land-result: {job_dir.name}")
  divided: dict[Path, str] = {}
  gone: dict[Path, Path] = {}
  if is_report:
    divided, gone = report_builds.divide(target_doc, text, attached)
    moved.update(gone)
    text = divided.pop(target_doc)
    destinations += [ *divided, *gone ]
  before: dict[Path, bytes | None] = {}
  created: list[Path] = []
  indexed = _query_indexed_paths(repo, [str(dest.resolve().relative_to(repo.resolve())) for dest in destinations])
  landed: list[str] = []

  # write and commit as one step: every destination comes back if the commit does not land
  try:
    # what every destination holds right now, so a failed commit can undo the whole landing
    before = _read_snapshot(destinations)
    created = _find_missing_folders(source_doc.parent, destinations)

    # the document, with its links pointed at the places its attachments take
    target_doc.parent.mkdir(parents = True, exist_ok = True)
    settings_root = spec_paths.find_settings_root(target_doc.parent)
    spec_paths.write_text_atomic(
        target_doc, doc_folders.heal_links(text, target_doc, settings_root, arriving = destinations, moved = moved),
    )
    landed.append(str(target_doc.resolve().relative_to(repo.resolve())))

    # then every attachment, at its place, under the basename the response declared
    for name in names[1:]:
      dest = target_doc.parent / places[name][0]
      dest.parent.mkdir(parents = True, exist_ok = True)
      if name in parts:
        spec_paths.write_text_atomic(dest, doc_folders.heal_links(
            _compose_part(target_doc, dest, returned_parts[name], places), dest, settings_root,
            arriving = destinations, note = target_doc, moved = moved,
        ))
      else:
        shutil.copyfile(job_dir / _RESULT_DIR / name, dest)
      landed.append(str(dest.resolve().relative_to(repo.resolve())))

    # then the file of every build whose entry changed, and a file whose entry moved into a folder goes
    for dest, entry in divided.items():
      dest.parent.mkdir(parents = True, exist_ok = True)
      spec_paths.write_text_atomic(dest, doc_folders.heal_links(
          entry, dest, settings_root, arriving = destinations, note = target_doc, moved = moved,
      ))
      landed.append(str(dest.resolve().relative_to(repo.resolve())))
    for path in gone:
      path.unlink(missing_ok = True)
      landed.append(str(path.resolve().relative_to(repo.resolve())))

    # one commit over exactly what this landing wrote, under this worker's own bot identity
    _commit(repo, landed)
  # the roll-back is the only thing this handler adds — the caller still decides what an
  # undeliverable job means, so the failure is re-raised exactly as it arrived
  except (subprocess.CalledProcessError, OSError, UnicodeDecodeError, spec_paths.SettingsError,
          spec_paths.VaultRootError):
    _unstage(repo, [ path for path in landed if path not in indexed ])
    _restore(before)
    _remove_folders(created)
    raise

  # the landing is committed, so the paths it wrote are the ones it reports
  return {_ACTION_KEY: _ACTION_LANDED, _LANDED_KEY: landed}


def land_job(job_dir: Path, asset_dir: Path) -> dict:
  """
  Land one finished job's `result/` where its own dispatch said the document belongs.

  Guarantees:
    - A dispatch with no usable target never yields a silent empty ending for a job that declared
      files: the answer is `refused` when the response declares files and `empty` only when it
      declares none.

  Args:
    job_dir: The finished job's bundle directory.
    asset_dir: The asset folder the job's document must land in.

  Returns:
    The result of `land_result` for the dispatch's target. When the dispatch names no usable
    target: `{"action": "refused", "landed": [], "reason": <one line>}` if the response declares
    files, `{"action": "empty", "landed": []}` if it declares none.

  Raises:
    subprocess.CalledProcessError: Propagated from `land_result`.
    OSError: If git or a file of the catalog cannot be read, or propagated from `land_result`.
    spec_paths.SettingsError: Propagated from `land_result`.
    spec_paths.VaultRootError: Propagated from `land_result`.
  """

  # Contract:
  # When the dispatch names no usable target, the answer is `refused` if the response declares
  # files and `empty` only if it declares none; declared files with nowhere to go are never
  # reported as an empty ending.

  target, reason = _resolve_target(job_dir, asset_dir)

  # with a usable target the landing itself decides the rest
  if target is not None:
    return land_result(job_dir, target)

  # files with nowhere to go are a refused landing, not an empty one
  if _declared_entries(_read_response(job_dir)):
    return _refuse_landing(job_dir, reason)
  return { _ACTION_KEY: _ACTION_EMPTY, _LANDED_KEY: [] }


def main_attachment_place(argv: list[str]) -> int:
  """
  Answer where a returned document's attachments sit and how its links read, for a collector outside this plugin.

  Reads one JSON object from stdin: `document`, the filename the document lands under; `body`, the document text as
  the expert returned it; `names`, the attachment filenames the response delivered; an optional string `path`, the
  document's absolute path, without which links written before a document took its own folder are not repaired; and
  an optional string `label`, the whole prefix each stderr line opens with, so a line reads `<label>: ...`; without
  a string `label` it is `attachment-place: <document filename>`. Prints `{"places": {<name>: <path>}, "body":
  <text>}`: each attachment's path relative to the document's own folder, and the document text with its links
  pointing at those paths.

  Guarantees:
    - The answer places and links the attachments exactly as a `land-result` landing of the same document would:
      a collector that writes each attachment at its printed path and the printed body as the document ends with
      the files where this plugin's own landing puts them.

  Args:
    argv: Command-line arguments, excluding the program name; the verb takes none.

  Returns:
    Exit code: 0 with the answer printed, 2 when the input is not such an object.

  Raises:
    OSError: When `path` is given and a file of the catalog cannot be read.
    spec_paths.VaultRootError: When `path` is given and the content root cannot be resolved; the `lazycortex-specs`
      entry answers it with exit code 2.
  """

  # Contract:
  # The answer places and links the attachments exactly as a `land-result` landing of the same document would: a
  # collector that writes each attachment at its printed path and the printed body as the document ends with the
  # files where this plugin's own landing puts them.

  # the verb takes its input on stdin only
  # waiver: argparse CLI signature -- program name shown in --help / usage
  argparse.ArgumentParser(prog = "lazycortex-specs attachment-place").parse_args(argv)

  # guard: an input that is not the documented object answers nothing
  try:
    request = json.loads(sys.stdin.read())
  except json.JSONDecodeError as error:
    sys.stderr.write(f"attachment-place: stdin is not JSON: {error}\n")
    return 2
  document = request.get(_DOCUMENT_KEY) if isinstance(request, dict) else None
  body = request.get(_BODY_KEY) if isinstance(request, dict) else None
  names = request.get(_NAMES_KEY) if isinstance(request, dict) else None
  if not isinstance(document, str) or not isinstance(body, str) or not isinstance(names, list) \
      or not all(isinstance(name, str) for name in names):
    # waiver: one-off human-facing message -- the verb's refusal line on stderr
    sys.stderr.write("attachment-place: stdin needs a string document, a string body and a list of names\n")
    return 2

  # the places and the rewritten body, as a landing of the document would make them
  owner = Path(document).name
  places = place_attachments(owner, body, names)
  label = request.get(_LABEL_KEY)
  fixed = fix_links(body, places, label if isinstance(label, str) else f"attachment-place: {owner}")
  path = request.get(_DOCUMENT_PATH_KEY)
  if isinstance(path, str):
    fixed = doc_folders.heal_links(
        fixed, Path(path), spec_paths.find_settings_root(Path(path).parent),
        arriving = [ Path(path).parent / place[0] for place in places.values() ],
    )
  print(json.dumps({ _PLACES_KEY: { name: place[0] for name, place in places.items() }, _BODY_KEY: fixed },
                   ensure_ascii = False))
  return 0


def main(argv: list[str]) -> int:
  """
  Land one finished job's result set from the command line, printing the result as JSON.

  Without `--target` the document goes where the job's own dispatch payload said, which must be
  inside `asset_dir`. With it, the
  caller names the target itself — the coordinator's cascade landing, whose document belongs to
  another asset — and the only bound left is the spec catalog's own content root.

  Guarantees:
    - With `--target`, the job bundle is retired after a `landed` or `empty` landing and never after a `refused` one.

  Notes:
    - Without `--target`, prints the answer of `land_job` and exits 0: `refused` when the dispatch names
      no usable target but the response declares files, `empty` when it declares none.
    - Otherwise prints the result of the landing: `landed`, `empty` or `refused`.
    - With `--target`, a `landed` or `empty` landing also retires the job bundle through the dispatch queue, so its
      dedup key frees; a `refused` one leaves the bundle unretired.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 on success, 2 when the job directory does not exist or an overridden target
    falls outside the catalog.
  """

  # Contract:
  # A landing run with `--target` retires the job bundle, freeing its dedup key for re-dispatch, when it ends
  # `landed` or `empty`; a `refused` landing leaves the bundle unretired, kept for diagnostics.

  # the CLI surface: a job bundle, the asset folder that anchors it, and the optional override
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs land-result")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("job_dir", type = Path)
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("asset_dir", type = Path)
  # waiver: argparse CLI signature -- option flag + default
  parser.add_argument("--target", type = Path, default = None,
                      # waiver: one-off human-facing message -- argparse help text
                      help = "land the document here instead of where the dispatch said")
  args = parser.parse_args(argv)

  # the job bundle, resolved once for every read below
  job_dir: Path = args.job_dir.resolve()

  # guard: the job bundle must exist before anything is read out of it
  if not job_dir.is_dir():
    sys.stderr.write(f"no job bundle: {job_dir}\n")
    return 2

  # the asset folder anchors both the repo-root lookup and the un-overridden containment check
  asset_dir: Path = args.asset_dir.resolve()

  # an overridden target answers to the catalog instead of to one asset folder
  if args.target is not None:
    target: Path = args.target.resolve()
    catalog = spec_paths.spec_content_root(flip_gate.repo_root(asset_dir))

    # guard: no override may place a document outside the spec catalog
    if not _is_inside(target, catalog):
      sys.stderr.write(f"target outside the spec catalog {catalog}: {target}\n")
      return 2
  else:
    # the dispatch's own target, with the same refused-or-empty answer the tick gets when there is none
    print(json.dumps(land_job(job_dir, asset_dir)))
    return 0

  # run the overridden landing and report it the same way every other lazycortex-specs worker does
  result = land_result(job_dir, target)

  # a delivered or empty landing spends the bundle: retire it so its dedup key frees; a refused one stays unretired
  # for diagnostics
  if result.get(_ACTION_KEY) != _ACTION_REFUSED:
    gate_dispatch.consume_stale_job(flip_gate.repo_root(asset_dir), job_dir.parent.name, job_dir.name)
  print(json.dumps(result))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
