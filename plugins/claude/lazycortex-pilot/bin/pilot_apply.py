"""
Logic behind the `apply-request` verb: the decision in a finished request is carried out and the request is archived.

The request's own side is settled here: what its routing decides, the name it takes in the archive, and the text it
ends with. The catalog's side belongs to the specs plugin, whose `enact-decision` verb creates and links the assets,
moves the request with every link to it, and commits the whole as one change, or puts everything back.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from pilot_routing import Decision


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
import pilot_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_requests  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_routing  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import pilot_stats  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_keys import DocKey, RequestStatus  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from pilot_process import TerminationHold, WorkerTerminated, run_child  # noqa: E402


# The sibling plugin that owns the spec catalog, and its verb that carries a decision out.
_SPECS_CLI = "lazycortex-specs"
_ENACT_VERB = "enact-decision"
_CWD_FLAG = "--cwd"

# The identity a decision is committed under.
_BOT_NAME = "lazy-pilot.request-apply"
_BOT_EMAIL = f"{_BOT_NAME}@bot.invalid"

# The heads of the callout a closed request carries above its title.
_CALLOUT_ACCEPTED = "> [!success] Request accepted #status/accepted"
_CALLOUT_REJECTED = "> [!warning] Request rejected #status/rejected"
# The tag that tells a status callout from the operator's own.
_STATUS_TAG_RE = re.compile(r"#status/\S+")
# The head line of any callout.
_CALLOUT_HEAD_RE = re.compile(r"^>\s*\[!")
# Why a request is rejected, and how the operator gets it back; the hint names the requests folder.
_REJECT_REASON = "> Routing prose named no resolvable target."
_REJECT_HINT = (
    "> To re-open: move the request back to {folder}/, set request_status: draft and delete review_result, "
    "then run the `open-request` command of lazycortex-pilot on it."
)

# An H1 line; captures its title.
_H1_RE = re.compile(r"^# (\S.*)$")
# The sections whose heading never names the request: the apply pass's input and the review's own records.
_FOREIGN_TITLES = frozenset({ "routing", "history", "review log" })
# The title of a request without one.
_DEFAULT_TITLE = "request"

# The keys and values of the printed answer.
_OUTCOME = "outcome"
_SUCCESS = "success"
_ERROR = "error"
_SKIP = "skip"
_WARNINGS = "warnings"
_SKIP_NOT_A_REQUEST = "not-a-request"
_SKIP_TERMINAL = "terminal-state-skip"
# The answer's counts, each with the list of the specs plugin's answer it counts.
_COUNTS = { "spawn_count": "spawned", "attach_count": "attached", "populated_count": "populated" }
# The categories of a refusal: a decision or a setup that cannot be applied, and a sibling that broke its contract.
_LOGICAL = "logical"
_TECHNICAL = "technical"
# How much of a sibling's error output a refusal quotes.
_ERROR_TAIL = 240


def _fail(category: str, message: str) -> int:
  """
  Print a refusal as a JSON object.

  Args:
    category: `logical` for a decision or a setup that cannot be applied, `technical` for a broken sibling.
    message: The cause, on one line.

  Returns:
    The exit code of a refusal.
  """
  print(json.dumps({ _OUTCOME: _ERROR, _ERROR: { "category": category, "message": message } }))
  return 1


def _skip(reason: str) -> int:
  """
  Print that there was nothing to apply.

  Args:
    reason: The token naming why.

  Returns:
    The exit code of a success.
  """
  print(json.dumps({ _OUTCOME: _SUCCESS, _SKIP: reason }))
  return 0


def _strip_routing(body: str) -> str:
  """
  Remove the entire `# Routing` H1 section from a body.

  Args:
    body: Request body (post-frontmatter).

  Returns:
    The body with the routing section excised; the blank lines meeting at the cut collapse to
    at most one blank line, and blank runs anywhere else are left as they are. Lines inside a
    fenced code block never start or end the section.
  """
  lines = pilot_frontmatter.split_lines(body, keepends = True)

  # a `# Routing` or H1 line quoted inside a fenced code block is code, never a section edge
  fenced = pilot_frontmatter.fenced_lines(lines)
  first = next(( idx for idx, row in enumerate(lines)
                 if not fenced[idx] and row.rstrip() == pilot_routing.ROUTING_H1 ), None)

  # guard: no routing section — nothing to excise, nothing to collapse
  if first is None:
    return body

  # the section runs to the next real H1, or to the end of the body
  last = next(( idx for idx in range(first + 1, len(lines)) if not fenced[idx] and re.match(r"# \S", lines[idx]) ),
              len(lines))
  start = sum(len(row) for row in lines[:first])
  end = start + sum(len(row) for row in lines[first:last])

  # only the seam the excision leaves is collapsed; blank runs elsewhere (a code block) are content
  head, tail = body[:start].rstrip("\n"), body[end:].lstrip("\n")
  seam = len(body[:start]) - len(head) + len(body[end:]) - len(tail)
  return head + "\n" * min(seam, 2) + tail


def _find_title(body: str) -> tuple[int, str] | None:
  """
  Find the H1 that names the request.

  Args:
    body: The request's text below its frontmatter.

  Returns:
    The offset of the heading's line and its title; None when the only H1 lines open the routing section or a
    review's record, or stand inside a fenced code block.
  """
  rows = pilot_frontmatter.split_lines(body, keepends = True)
  offset = 0
  for row, is_code in zip(rows, pilot_frontmatter.fenced_lines(rows), strict = True):
    heading = None if is_code else _H1_RE.match(row)

    # the first heading that is the request's own is its title
    if heading and (title := heading.group(1).strip()).lower() not in _FOREIGN_TITLES:
      return offset, title
    offset += len(row)
  return None


def _strip_prior_status_callout(body: str) -> str:
  """
  Drop any leading `> [!...] ... #status/<x>` callout block above the request's title.

  In a body without a title only the callouts it opens with count as leading.

  Args:
    body: The request's text below its frontmatter.

  Returns:
    Body with the leading status callout (and one trailing blank line) removed
    when present; unchanged otherwise.
  """
  # without a title the leading part ends at the first line of the request's own text
  if (found := _find_title(body)) is not None:
    start = found[0]
  else:
    rows = pilot_frontmatter.split_lines(body, keepends = True)
    own = next(( idx for idx, row in enumerate(rows) if row.strip() and not row.startswith(">") ), len(rows))
    start = sum(len(row) for row in rows[:own])

  # the lines above that point are walked once, a status callout's lines dropped and every other line kept
  out_lines: list[str] = []
  in_status_callout = False
  above = pilot_frontmatter.split_lines(body[:start], keepends = True)
  for line, is_code in zip(above, pilot_frontmatter.fenced_lines(above), strict = True):
    # the callout's own head decides, so a plain quote or another callout that mentions the tag is kept
    if not is_code and _CALLOUT_HEAD_RE.match(line):
      in_status_callout = _STATUS_TAG_RE.search(line) is not None

    # the callout ends at its first line that is no quote; one blank line there leaves with it
    elif in_status_callout and not line.startswith(">"):
      in_status_callout = False
      if not line.strip():
        continue

    # every line outside the status callout is the request's own
    if not in_status_callout:
      out_lines.append(line)
  return "".join(out_lines) + body[start:]


def _insert_status_callout(body: str, callout: str) -> str:
  """
  Insert the rendered status callout one blank line above the request's title.

  Args:
    body: Body with any prior status callout already stripped.
    callout: Rendered callout block (no trailing newline).

  Returns:
    Body with the callout placed above the title (or at the start when there is none).
  """
  # a body without a title gets the callout at its start
  found = _find_title(body)
  start = found[0] if found else 0
  above = body[:start]

  # a line of text right above would take the callout into its own block, so a blank line parts them
  gap = "\n" if above and pilot_frontmatter.split_lines(above)[-1].strip() else ""
  return above + gap + callout + "\n\n" + body[start:]


def _render(text: str, *, request_class: str, status: str, callout: str) -> str:
  """
  Render the text a request ends with.

  Args:
    text: The request's present text.
    request_class: The class the request ends with.
    status: The status that closes the request.
    callout: The callout placed above the title.

  Returns:
    The text with the class, the status and its mirror tag set, the routing section and any older status callout
    gone, and the callout in place.
  """
  _values, end = pilot_frontmatter.parse(text)
  fields = pilot_frontmatter.set_scalar(text[:end], DocKey.REQUEST_CLASS, request_class)
  fields = pilot_frontmatter.set_scalar(fields, DocKey.REQUEST_STATUS, status)
  prefix = pilot_keys.REQUEST_TAG_PREFIX
  fields = pilot_frontmatter.sweep_tag(fields, prefix, f"{prefix}{status}")
  return fields + _insert_status_callout(_strip_prior_status_callout(_strip_routing(text[end:])), callout)


def _targets(decision: Decision) -> dict:
  """
  Hand a decision's targets over in the words of the specs plugin.

  Args:
    decision: The decision.

  Returns:
    The input fields of `enact-decision` that name what to register, create, attach and reference.
  """
  return {
      "products": [ { "key": product.key, "path": product.path } for product in decision.products ],
      "spawns": [
          { "type": spawn.kind, "slug": spawn.slug, "product": spawn.product, "path": spawn.path,
            "targets": spawn.targets }
          for spawn in decision.spawns
      ],
      "attaches": [ { "target": attach.target, "drop": attach.drop } for attach in decision.attaches ],
      "references": decision.references,
  }


def _apply(request: Path, *, author_name: str, author_email: str) -> int:
  """
  Apply one finished request.

  Args:
    request: The request's note.
    author_name: The name the change is committed under.
    author_email: The e-mail address the change is committed under.

  Returns:
    0 when the request was applied or there was nothing to apply, 1 when the decision was refused.

  Raises:
    WorkerTerminated: When the worker or the specs plugin was asked to stop.
    ValueError: When the settings file exists and does not read as a JSON object, or the request is not UTF-8 text.
    OSError: When the request, its folder or the requests folder cannot be read.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """
  # settings that cannot be read as a JSON object refuse the pass at once: every lookup below would otherwise answer
  # from the defaults, and the request would be rejected on that answer
  settings_root = pilot_paths.find_settings_root(request.parent)
  pilot_paths.require_valid_settings(settings_root)

  # guard: the routine's masks also reach attachments and the folder's own note; exit 0 keeps the daemon from
  # running the command on the same file again
  if not pilot_requests.is_request(request) or (folder := pilot_requests.folder_of(request)) is None:
    return _skip(_SKIP_NOT_A_REQUEST)
  text = pilot_paths.read_text(request)
  values, end = pilot_frontmatter.parse(text)

  # guard: a request that is closed already has nothing left to apply
  if values.get(DocKey.REQUEST_STATUS) in RequestStatus.TERMINAL:
    return _skip(_SKIP_TERMINAL)

  # an answer the operator ticked and no writer folded yet is folded first, so the tick decides, never a stale line
  # of the block
  body, _folded = pilot_routing.fold_routing_answers(text[end:], pilot_routing.product_roots(settings_root))
  try:
    decision = pilot_routing.parse_decision(body, pilot_routing.load_asset_types(settings_root))
  except pilot_routing.RoutingError as error:
    return _fail(_LOGICAL, str(error))
  request_class = decision.request_class or values.get(DocKey.REQUEST_CLASS) or pilot_keys.CLASS_UNKNOWN

  # Domain(pilot.requests):
  # # An applied request leaves the requests folder for the archive
  # Applying a request takes it out of the requests folder into the archive kept inside that folder, whatever the
  # outcome: accepted, accepted as a mere reference to what already exists, or rejected. The folder therefore shows
  # only the requests that still wait for work. The request takes the name the routing decision gives it, which
  # describes its content better than whatever the operator typed, and keeps its own name when the routing gives
  # none. A given name that is not a valid name is ignored with a warning.
  #
  # The path changes once, straight to its final form and before any link to the request is written, so every
  # record of this application already names the archived place. The move is part of the same commit as the rest
  # of the application. A pass that fails before that commit puts the request back where it waited, unchanged, and
  # the next pass starts afresh; a document somebody else has written meanwhile keeps that writing. Once the
  # commit has landed, the request stays archived whatever fails afterwards.

  # a decision that names no target of any kind has nothing to apply, so the request is rejected; one that only
  # references what already exists is an accepted request
  place = pilot_requests.plan_archive(request, decision.name)
  status = RequestStatus.ACCEPTED if decision.has_targets else RequestStatus.REJECTED
  marker = f"<!-- links:{uuid.uuid4().hex} -->" if decision.has_targets else None
  home = folder.resolve().relative_to(settings_root).as_posix()
  callout = [ _CALLOUT_REJECTED, _REJECT_REASON, _REJECT_HINT.format(folder = home) ]
  if marker is not None:
    callout = [ _CALLOUT_ACCEPTED, f"> {marker}" ]

  # the counters of the folder's note, where it keeps any, change in the same commit
  try:
    summary = pilot_stats.refresh_text(folder, changes = { request: status })
    cli = pilot_paths.require_plugin_cli(_SPECS_CLI, settings_root)
  except RuntimeError as error:
    return _fail(_LOGICAL, str(error))

  # every path is named from the settings root
  def rel(path: Path) -> str:
    return ( path.parent.resolve() / path.name ).relative_to(settings_root).as_posix()

  # the specs plugin carries the decision out, moves the request and commits, or puts everything back
  order = {
      "document": rel(request),
      "move": { "note": rel(place.note), "folder": [ rel(path) for path in place.folder ] if place.folder else None },
      "title": found[1] if (found := _find_title(body)) else _DEFAULT_TITLE,
      **_targets(decision),
      "text": _render(text, request_class = request_class, status = status, callout = "\n".join(callout)),
      "links_marker": marker,
      "writes": [ { "path": rel(folder / pilot_requests.REQUESTS_NOTE), "text": summary } ] if summary else [],
      "subject": f"{_BOT_NAME}: {rel(place.note)} -> {status}",
      "author_name": author_name, "author_email": author_email,
  }
  done = run_child([ sys.executable, str(cli), _ENACT_VERB, _CWD_FLAG, str(settings_root) ], cwd = settings_root,
                   input_text = json.dumps(order, ensure_ascii = False))

  # guard: a child that was asked to stop has put everything back or finished its commit, and stopped
  if done.returncode == pilot_keys.EXIT_TERMINATED:
    raise WorkerTerminated(f"{_ENACT_VERB} was terminated")
  try:
    answer = json.loads(done.stdout)
  except ValueError:
    answer = None

  # guard: an exit without a readable answer is a broken sibling, never an applied request
  if not isinstance(answer, dict):
    tail = ( done.stderr or done.stdout ).strip()[-_ERROR_TAIL:]
    return _fail(_TECHNICAL, f"{_SPECS_CLI} {_ENACT_VERB} exit={done.returncode} without a JSON answer: {tail}")

  # guard: a refusal is the specs plugin's own answer and is passed on as it is
  if done.returncode != 0:
    print(json.dumps(answer))
    return 1

  # the counts let the calling routine report what the decision produced
  counts = { count: len(answer.get(listed) or []) for count, listed in _COUNTS.items() }
  print(json.dumps({
      _OUTCOME: _SUCCESS, "result": status, "request_class": request_class,
      **( counts if decision.has_targets else {} ),
      _WARNINGS: [ *( f"request name: '{raw}' is not a valid name" for raw in decision.invalid_names ),
                   *( answer.get(_WARNINGS) or [] ) ],
  }))
  return 0


def main(argv: list[str]) -> int:
  """
  Run the `apply-request` verb on one request file.

  Guarantees:
    - The request is never changed or moved here: the move, the new text and every change in the spec catalog are one
      order to the specs plugin, which lands it as one commit or puts everything back.
    - A SIGTERM reaches the specs plugin's process, and the verb ends only after that process has ended, with exit
      code 143 and one stderr line.

  Args:
    argv: The verb's arguments: the request file and the optional `--author-name` and `--author-email`.

  Returns:
    0 when the request was applied, was closed already, or the markdown file is no request; 1 when the decision was
    refused; 2 when the file does not exist or is not a markdown file; 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2, when an argument is missing, unknown or malformed.
    ValueError: When the settings file exists and does not read as a JSON object, or the request is not UTF-8 text.
    OSError: When the request, its folder or the requests folder cannot be read.
    pilot_paths.VaultRootError: When the content root of the spec catalog cannot be resolved from the settings.
  """

  # Contract:
  # The request is NEVER changed or moved here. The move, the new text and every change in the spec catalog are one
  # order to the specs plugin, which lands it as one commit or puts everything back, so a pass that fails leaves the
  # request where it waited, byte for byte.

  # Contract:
  # A SIGTERM reaches the specs plugin's process, and the verb ends only after that process has ended, with exit
  # code 143 and one stderr line, never a traceback.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-pilot apply-request")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("file", type = Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--author-name", default = _BOT_NAME)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--author-email", default = _BOT_EMAIL)
  args = parser.parse_args(argv)
  request: Path = args.file.resolve()

  # guard: a missing file, or one that is not markdown, is no request to apply
  if not request.is_file() or request.suffix.lower() != pilot_keys.MD_SUFFIX:
    sys.stderr.write(f"not a markdown file: {request}\n")
    return pilot_keys.EXIT_REFUSED

  # the runtime asks a worker that outlived its timeout to stop before it kills it
  TerminationHold.install()
  try:
    return _apply(request, author_name = args.author_name, author_email = args.author_email)
  except WorkerTerminated as stop:
    sys.stderr.write(f"apply-request: {stop}; the pass stopped\n")
    return pilot_keys.EXIT_TERMINATED
