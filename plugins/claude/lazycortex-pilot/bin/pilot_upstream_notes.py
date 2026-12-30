"""
Text of the mirror's documents: unit notes, source notes and the requests opened from units, written and read back.
"""
from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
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
# pylint: disable-next=import-error,wrong-import-position
from pilot_upstream_keys import (  # noqa: E402
    HASH_DISPLAY_LEN, NoteHeading, SkipKey, UPSTREAM_ACTION_LABELS, UnitDir, UpstreamAction, UpstreamKey,
    UpstreamRole, UpstreamSourceKey, UpstreamSourceStatus, UpstreamStatus,
)


# Known forge hosts mapped to the path segment their blob-view URL puts before the revision.
_KNOWN_FORGE_HOSTS = {
    "github.com": "blob",
    "gitea.com": "src/commit",
    "codeberg.org": "src/commit",
}

# GitLab's blob-URL shape differs from the table above (`-/blob` segment); `.com` plus any
# self-hosted `gitlab.*` subdomain share it.
_GITLAB_COM = "gitlab.com"
_GITLAB_SUBDOMAIN_PREFIX = "gitlab."

# Placeholder line of an empty section.
_NONE_MARKER = "_(none)_"

# The shipped icon registry, and the keys of one matcher in it.
_ICON_REGISTRY = Path(__file__).resolve().parent.parent / "references" / "lazy-pilot.iconize-registry.json"
_ICON_MATCHERS = "matchers"
_ICON_WHEN = "when"
_ICON_RESOLVE = "resolve"
_ICON_PRIORITY = "priority"
_ICON_NAME = "iconName"
_ICON_COLOR = "iconColor"
# Opening of a template token: an icon name carrying it borrows the note's own icon rather than naming one.
_ICON_BORROW_MARK = "{{"

# Frontmatter keys of a note's tags and of its icon paint.
_TAGS_KEY = "tags"
ICONIZE_ICON = "iconize_icon"
ICONIZE_COLOR = "iconize_color"
_SOURCE_NOTE_ICON = "LiGitFork"

# Domain(obsidian.icon-resolution):
# # Intake shelf accent colour
# Colour marks state, and an ordinary container carries none at all, but the intake shelf is the deliberate exception
# to that rule. The requests folder and every upstream note are where unprocessed material lands, so they must be
# findable at a glance among otherwise colourless containers. They are painted with a fixed accent chosen to sit
# outside the state palette entirely, so an intake shelf can never be misread as an asset sitting in some state.

# accent colour shared by the root upstream catalog note and every per-source note
INTAKE_COLOR = "#f0abfc"

# The line beside a mount refused for its overlapping globs, and the opening of a Dataview block.
_MOUNT_REFUSED_REASON = "mount refused: overlapping `units` globs"
_DATAVIEWJS_FENCE = "```dataviewjs"

# A line an earlier render left as a section's explainer: a comment, or its former italic form.
_EXPLAINER_LINE_RE = re.compile(r"^(?:\*[^*].*\*|<!--(?!\s*spec:).*-->)\s*$")

# The core verb that places a history line, its flag and the fields it takes and answers with.
_HISTORY_VERB = "history-append"
_STDIN_FLAG = "--stdin"
_TEXT = "text"
_LINE = "line"
_DATE = "date"
# How many characters of an unusable answer an error message quotes.
_ANSWER_ECHO = 240

# the lockit key of the one-liner rendered under each generated section heading, by heading —
# the bot note documents itself so the operator never has to guess what a section means
_EXPLAINER_KEYS: dict[str, str] = {
    NoteHeading.ACTIONS: "upstream-explainer.actions",
    NoteHeading.SKIPPED_CURRENT: "upstream-explainer.not-mirrored-current",
    NoteHeading.SKIPPED_PROCESSED: "upstream-explainer.not-mirrored-processed",
    NoteHeading.HISTORY: "upstream-explainer.history",
    NoteHeading.FETCH_STATUS: "upstream-explainer.fetch-status",
    NoteHeading.INVALID_NAMES: "upstream-explainer.invalid-names",
    NoteHeading.UNITS: "upstream-explainer.units",
}


def today() -> str:
  """
  Name the current day in UTC.

  Returns:
    The ISO date.
  """
  return datetime.now(UTC).date().isoformat()


def _with_explainer(section: str, lang: str) -> str:
  """
  Insert the section's comment explainer line right under its heading.

  Idempotent: an explainer already present under the heading (any language or form, from a prior
  render) is replaced rather than stacked.

  Args:
    section: A rendered section — heading line plus body.
    lang: The vault's authoring language; falls back to English per line.

  Returns:
    The section with exactly one explainer line under the heading, or unchanged when no
    explainer is defined for its heading.
  """
  heading, _, rest = section.partition("\n")

  # guard: a heading without a defined explainer renders exactly as it came
  if (key := _EXPLAINER_KEYS.get(heading)) is None:
    return section

  # an explainer an earlier render left, a comment or the former italic form, is replaced instead of stacked
  first, _, remainder = rest.partition("\n")
  if _EXPLAINER_LINE_RE.match(first):
    rest = remainder
  return f"{heading}\n<!-- {pilot_lockit.Lockit.text(key, lang)} -->\n{rest}"


def _forge_blob_url(url: str, revision: str, path: str) -> str | None:
  """
  Best-effort web-viewer link for one file at one revision of a mirrored source.

  Args:
    url: The source's configured git URL (SSH or HTTPS form).
    revision: Commit SHA the link should pin to.
    path: File path relative to the repo root.

  Returns:
    An HTTPS blob-view URL, or `None` when the host isn't recognised.
  """
  # limit: an unlisted forge host gets no link, a per-source `forge` field in the mirror source config

  # normalise `git@host:owner/repo.git` to `host/owner/repo`
  ssh_match = re.match(r"^git@([^:]+):(.+?)(?:\.git)?$", url)
  if ssh_match:
    host, owner_repo = ssh_match.group(1), ssh_match.group(2)
  else:
    https_match = re.match(r"^https?://([^/]+)/(.+?)(?:\.git)?$", url)

    # guard: neither SSH nor HTTPS shape recognised
    if not https_match:
      return None
    host, owner_repo = https_match.group(1), https_match.group(2)
  if host in _KNOWN_FORGE_HOSTS:
    return f"https://{host}/{owner_repo}/{_KNOWN_FORGE_HOSTS[host]}/{revision}/{path}"
  if host == _GITLAB_COM or host.startswith(_GITLAB_SUBDOMAIN_PREFIX):
    return f"https://{host}/{owner_repo}/-/blob/{revision}/{path}"
  return None


def _render_skipped_section(heading: str, items: list[dict], url: str, revision: str) -> str:
  """
  Render one skipped-file list section of a unit note.

  Args:
    heading: The section's H1 heading text.
    items: Skip entries, each carrying `path`, `reason`, and optionally `size` / `hash`.
    url: The source's configured git URL, for forge-link building.
    revision: Source commit SHA the entries were observed at.

  Returns:
    The heading plus one bullet per entry, or a `_(none)_` placeholder when `items` is empty.
  """
  # guard: nothing skipped this state — placeholder line, not an empty section
  if not items:
    return f"{heading}\n{_NONE_MARKER}\n"
  lines = [heading]
  for item in items:
    # the entry's recorded facts; size and hash are optional and absent on some skip reasons
    path = item.get(SkipKey.PATH, "")
    reason = item.get(SkipKey.REASON, "")
    size = item.get(SkipKey.SIZE)
    digest = item.get(SkipKey.HASH)

    # the bullet reads path, size when known, then the reason
    bits = [f"`{path}`"]
    if size is not None:
      bits.append(f"{size} bytes")
    bits.append(reason)

    # a hashed entry also shows its short digest and, when the forge is known, a source link
    if digest:
      bits.append(f"sha256:`{digest[:HASH_DISPLAY_LEN]}`")
    link = _forge_blob_url(url, revision, path) if digest else None
    if link:
      bits.append(f"[source]({link})")
    lines.append("- " + " — ".join(bits))
  return "\n".join(lines) + "\n"


def label_for_status(content_status: str) -> str | None:
  """
  Map an actionable content status to its `# Actions` checkbox label.

  Args:
    content_status: `UpstreamStatus.NEW` or `UpstreamStatus.DRIFTED` — the status a postponed
      unit would carry were it not shadowed by its postpone toggle.

  Returns:
    The matching `UpstreamAction` label, or `None` when `content_status` carries no checkbox.
  """
  return {
      UpstreamStatus.NEW: UpstreamAction.TAKE_INTO_WORK,
      UpstreamStatus.DRIFTED: UpstreamAction.PROCESS_UPDATE,
  }.get(content_status)


def _render_actions(status: str, *, gated: bool = False, resume_label: str | None = None) -> str:
  """
  Render a unit note's `# Actions` section body for one computed status.

  `UpstreamStatus.NEW` and `UpstreamStatus.DRIFTED` carry the primary operator checkbox plus a
  `POSTPONE` checkbox alongside it, rendered as siblings; a `UpstreamStatus.POSTPONED` unit
  carries its resume checkbox (when `resume_label` is given) plus the `POSTPONE` box rendered
  TICKED — the postpone is a toggle: the operator unticks it to release the unit without
  a request, or ticks the resume box, which takes the unit into work and cancels the postpone
  in the same tick. Every other status renders an inert one-line note.
  A gated unit — one whose canon note is an unreleased status note — never carries a checkbox
  regardless of status.

  Args:
    status: The unit's current `UpstreamStatus` value.
    gated: Whether the unit's own canon note (mirrored into `source/`) is an unreleased status note.
    resume_label: The `UpstreamAction` label a postponed unit's own content status would carry,
      rendered as its checkbox; ignored for any status other than `UpstreamStatus.POSTPONED`.

  Returns:
    The `# Actions` heading plus body.
  """
  # a released-gated unit gets no checkbox at all, whatever its status
  if gated:
    return f"{NoteHeading.ACTIONS}\n_(no action needed — upstream asset not released yet)_\n"

  # a new or drifted unit offers its primary action with a postpone box beside it
  label = label_for_status(status)
  if label:
    return f"{NoteHeading.ACTIONS}\n- [ ] {label}\n- [ ] {UpstreamAction.POSTPONE}\n"

  # a postponed unit with actionable content offers its resume box and shows the postpone ticked,
  # so unticking it releases the unit
  if status == UpstreamStatus.POSTPONED and resume_label:
    return (
        f"{NoteHeading.ACTIONS}\n- [ ] {resume_label}\n- [x] {UpstreamAction.POSTPONE}\n"
        "_(postponed by operator — untick Postpone to release without a request; ticking the "
        "box above takes the unit into work and cancels the postpone)_\n"
    )

  # every other status renders an inert note naming why nothing is to be done
  notes = {
      UpstreamStatus.IN_REVIEW: "request in review",
      UpstreamStatus.POSTPONED: "postponed by operator",
      UpstreamStatus.PROCESSED: "up to date",
      UpstreamStatus.ORPHANED: "directory removed from source",
      UpstreamStatus.INVALID: "no markdown files in this directory",
      UpstreamStatus.EXCLUDED: "excluded from mount configuration",
  }
  return f"{NoteHeading.ACTIONS}\n_(no action needed — {notes.get(status, status)})_\n"


def extract_skipped(body: str, heading: str) -> list[dict]:
  """
  Parse a previously-rendered skipped-file section back into structured entries.

  Only understands the listing this module itself renders — good enough to compare
  the current skip-list against the last-processed one for drift detection.

  Args:
    body: A unit note's full body text.
    heading: The H1 heading naming the section to extract (e.g. `NoteHeading.SKIPPED_PROCESSED`).

  Returns:
    List of `{path, hash}` dicts recovered from the section's bullet lines; empty when the
    heading is absent or the section carries only the `_(none)_` placeholder.
  """
  # a note written before the heading rename still carries the legacy heading — read it once;
  # the next render rewrites the note under the new name
  if heading not in body:
    legacy = {
        NoteHeading.SKIPPED_CURRENT: NoteHeading.LEGACY_SKIPPED_CURRENT,
        NoteHeading.SKIPPED_PROCESSED: NoteHeading.LEGACY_SKIPPED_PROCESSED,
    }.get(heading)

    # guard: section not present under either name (first-ever write)
    if not legacy or legacy not in body:
      return []
    heading = legacy
  after = body.split(heading, 1)[1]
  section = after.split("\n#", 1)[0]
  out: list[dict] = []
  for line in section.splitlines():
    # only bullet lines carry an entry
    if not line.startswith("- `"):
      continue
    path_match = re.match(r"^- `([^`]+)`", line)
    hash_match = re.search(r"sha256:`([0-9a-f]+)`", line)
    if path_match:
      out.append({
          SkipKey.PATH: path_match.group(1),
          SkipKey.HASH: hash_match.group(1) if hash_match else "",
      })
  return out


def _resolve_upstream_icon(status: str) -> tuple[str, str]:
  """
  Resolve the icon and colour a unit note of one upstream status carries.

  Reads the plugin's shipped iconize registry and walks, highest priority first, the matchers a
  unit note of that status satisfies, so the rendered note is born fully painted and no later
  repaint has to rewrite it inside the write-to-commit window. A matcher that borrows the note's
  own icon names none: it lends its colour, and the icon comes from the next matcher that names
  one.

  Args:
    status: The unit's current `UpstreamStatus` value.

  Returns:
    Two-tuple of icon name and colour; either is empty when no satisfied matcher supplies it (the
    note then carries no key for it, exactly as an unregistered status always did).
  """
  # guard: a checkout without the shipped registry renders unpainted rather than failing the tick
  if not _ICON_REGISTRY.is_file():
    return "", ""
  note_fm = {
      f"frontmatter.{UpstreamKey.STATUS}": status, f"frontmatter.{pilot_keys.DocKey.ROLE}": UpstreamRole.UNIT,
  }
  matchers = [
      entry for entry in json.loads(_ICON_REGISTRY.read_text(encoding = "utf-8")).get(_ICON_MATCHERS, [])
      if all(note_fm.get(key) == value for key, value in entry.get(_ICON_WHEN, {}).items())
  ]
  icon = color = ""

  # highest priority first, as the engine walks: the first colour wins, and the first icon that
  # is a real name — a borrow token names no icon, so the walk carries on past it
  for entry in sorted(matchers, key = lambda entry: int(entry.get(_ICON_PRIORITY, 0)), reverse = True):
    resolve = entry.get(_ICON_RESOLVE, {})
    color = color or resolve.get(_ICON_COLOR, "")
    name = resolve.get(_ICON_NAME, "")
    if not icon and name and _ICON_BORROW_MARK not in name:
      icon = name
  return icon, color


def render_unit_note(
    *, unit_path: str, status: str, revision: str, url: str,
    skipped_current: list[dict], skipped_processed: list[dict], history_body: str,
    gated: bool = False, postponed_hash: str | None = None, resume_label: str | None = None,
    request_wikilink: str | None = None, lang: str = pilot_keys.LANG_EN,
) -> str:
  """
  Render one unit's full folder-note text.

  Args:
    unit_path: The unit's own path, relative to its mount's `source_path`.
    status: The unit's current `UpstreamStatus` value.
    revision: Source commit SHA the unit's `source/` was last synced from.
    url: The owning source's configured git URL.
    skipped_current: Current-state skip entries.
    skipped_processed: Last-processed-state skip entries (empty until the accept step first
      writes one).
    history_body: The complete `# History` section text to render, already carrying any newly
      appended entry; empty renders the empty-state placeholder.
    gated: Whether the unit's own canon note is an unreleased status note — suppresses the
      operator checkbox regardless of `status`.
    postponed_hash: The stored postponed-state hash, carried through frontmatter only while
      `status` is `UpstreamStatus.POSTPONED`.
    resume_label: The `UpstreamAction` label a postponed unit's own content status would carry,
      threaded through to `_render_actions`; ignored for any status other than
      `UpstreamStatus.POSTPONED`.
    request_wikilink: The active request's wikilink target, carried through frontmatter only
      while `status` is `UpstreamStatus.IN_REVIEW`.
    lang: The vault's authoring language, selecting each section's explainer line.

  Returns:
    Full note text: frontmatter, title, `# Actions`, both not-mirrored sections, `# History` —
    every generated section carrying its explainer as an HTML comment right under the heading.
  """
  title = unit_path.rsplit("/", 1)[-1]

  # both extra frontmatter lines are status-scoped: the postponed hash only survives while
  # postponed, the request link only while in-review — every other status carries neither
  postponed_line = (
      f"{UpstreamKey.POSTPONED_HASH}: {postponed_hash}\n"
      if status == UpstreamStatus.POSTPONED and postponed_hash else ""
  )
  request_line = (
      f"{UpstreamKey.REQUEST}: {pilot_frontmatter.yaml_scalar(f'[[{request_wikilink}]]')}\n"
      if status == UpstreamStatus.IN_REVIEW and request_wikilink else ""
  )

  # the status paint is rendered in, not repainted after — the note leaves this function fully
  # final, so the commit step never has to rewrite it between write and stage
  icon, color = _resolve_upstream_icon(status)
  icon_lines = (f"{ICONIZE_ICON}: {icon}\n" if icon else "") + (
      f"{ICONIZE_COLOR}: \"{color}\"\n" if color else "")

  # assemble the fixed-order frontmatter block, with the two status-scoped lines spliced in
  frontmatter = (
      "---\n"
      f"{UpstreamKey.STATUS}: {status}\n"
      f"{UpstreamKey.REVISION}: {revision}\n"
      f"{postponed_line}"
      f"{request_line}"
      "tags:\n"
      f"  - upstream/{status}\n"
      f"spec_role: {UpstreamRole.UNIT}\n"
      f"{icon_lines}"
      "---\n"
  )

  # the body's fixed section order — title, actions, both not-mirrored lists, history; every
  # generated section gets its self-documenting explainer line spliced under the heading
  sections = [
      f"# {title} — upstream unit\n",
      _with_explainer(_render_actions(status, gated = gated, resume_label = resume_label), lang),
      _with_explainer(_render_skipped_section(NoteHeading.SKIPPED_CURRENT, skipped_current, url, revision), lang),
      _with_explainer(
          _render_skipped_section(NoteHeading.SKIPPED_PROCESSED, skipped_processed, url, revision), lang,
      ),
      _with_explainer(history_body or f"{NoteHeading.HISTORY}\n{_NONE_MARKER}\n", lang),
  ]
  return frontmatter + "\n" + "\n".join(sections)


def read_note(path: Path) -> tuple[dict, str]:
  """
  Read a unit note's frontmatter and body.

  Args:
    path: The note's path.

  Returns:
    `(frontmatter, body)`; `({}, "")` when the file doesn't exist yet.
  """
  # guard: first-ever tick for this unit — nothing to read
  if not path.is_file():
    return {}, ""
  text = pilot_paths.read_text(path)
  fm, end = pilot_frontmatter.parse(text)
  return fm, text[end:]


def history_section(body: str) -> str:
  """
  Extract a unit note's existing `# History` section verbatim.

  `# History` is always this module's last-rendered section, so everything from its heading to
  the end of the text is the whole section.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    The `# History` heading plus its body, or `""` when the note has none yet.
  """
  # guard: no note yet, or a note predating this section
  if NoteHeading.HISTORY not in body:
    return ""
  return body[body.index(NoteHeading.HISTORY):]


def journal_history(repo: Path, existing_body: str, tail: str) -> str:
  """
  Return the note's `# History` section with one new upstream-tick line appended.

  The line lands under today's day group in the shared journal layout, and a section holding only
  the empty-state placeholder counts as having no history, so the first real entry replaces it.

  Args:
    repo: Repository root.
    existing_body: The unit note's body text as it stood before this tick.
    tail: The outcome's one-line message, without date or author.

  Returns:
    The full `# History` section text, new line included.

  Raises:
    RuntimeError: If the core verb refuses the append or cannot be resolved.
  """
  # the section as it stands; one holding only the empty-state placeholder carries no history yet
  section = history_section(existing_body)
  entries = [
      line for line in pilot_frontmatter.split_lines(section)[1:]
      if line.strip() and not _EXPLAINER_LINE_RE.match(line)
  ]
  if entries == [ _NONE_MARKER ]:
    section = ""

  # the shared journal writer places the line under today's day group
  return _append_history(repo, section, tail)


def _append_history(repo: Path, text: str, line: str) -> str:
  """
  Place one history line under today's day group of a text, through the core verb that owns the section's shape.

  Args:
    repo: The settings root.
    text: The text holding the history section, or an empty one.
    line: The line to record, without a leading bullet.

  Returns:
    The text with the line in place.

  Raises:
    RuntimeError: When the core verb cannot be resolved, refuses the line, or answers without the text.
  """
  # undecodable bytes are replaced, so the answer is judged by its exit code and its shape, never by a decode error
  proc = subprocess.run(
      [ sys.executable, str(pilot_paths.resolve_core_cli(repo)), _HISTORY_VERB, _STDIN_FLAG ],
      input = json.dumps({ _TEXT: text, _LINE: line, _DATE: today() }), capture_output = True, text = True,
      check = False, encoding = "utf-8", errors = pilot_keys.DECODE_ERRORS,
  )

  # guard: the verb refused the line, so its own message is what the caller hears
  if proc.returncode != 0:
    raise RuntimeError(f"{_HISTORY_VERB} refused: {proc.stderr.strip() or proc.stdout.strip()}")

  # an answer that does not parse is the verb failing in all but its exit code
  try:
    answer = json.loads(proc.stdout)
  except ValueError as error:
    raise RuntimeError(f"{_HISTORY_VERB} answered no JSON: {proc.stdout.strip()[:_ANSWER_ECHO]}") from error
  placed = answer.get(_TEXT) if isinstance(answer, dict) else None

  # guard: an answer that carries no text is as unusable as a refusal
  if not isinstance(placed, str):
    raise RuntimeError(f"{_HISTORY_VERB} answered without `{_TEXT}`: {proc.stdout.strip()[:_ANSWER_ECHO]}")
  return placed


def is_action_ticked(body: str, label: str) -> bool:
  """
  Check whether a unit note's `# Actions` section carries `label`'s checkbox ticked.

  Reads `body` as it stood before this tick's own rewrite — the operator's own last commit —
  so a tick this same pass is about to re-render never shadows the trigger it is meant to act on.

  Args:
    body: A unit note's full body text (frontmatter stripped), read prior to this tick.
    label: The `UpstreamAction` checkbox label to look for.

  Returns:
    `True` when a ticked `- [x] <label>` line appears under `# Actions`.
  """
  return f"- [x] {label}" in _actions_section(body)


def has_unticked_action(body: str, label: str) -> bool:
  """
  Check whether a unit note's `# Actions` section carries `label`'s checkbox present but unticked.

  Distinct from a missing box: a postponed note rendered before the postpone toggle existed
  carries no `POSTPONE` line at all, and its absence must not read as an operator cancel.

  Args:
    body: A unit note's full body text (frontmatter stripped), read prior to this tick.
    label: The `UpstreamAction` checkbox label to look for.

  Returns:
    `True` when an unticked `- [ ] <label>` line appears under `# Actions`.
  """
  return f"- [ ] {label}" in _actions_section(body)


def _actions_section(body: str) -> str:
  """
  Extract a unit note's `# Actions` section body, empty when the section is absent.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    The text between the `# Actions` heading and the next H1, or `""` without the heading.
  """
  # guard: no actions section at all yet — nothing to search
  if NoteHeading.ACTIONS not in body:
    return ""
  return body.split(NoteHeading.ACTIONS, 1)[1].split("\n#", 1)[0]


def unknown_action_labels(body: str) -> list[str]:
  """
  Read every checkbox label under a unit note's `# Actions` section, regardless of tick state.

  Args:
    body: A unit note's full body text (frontmatter stripped).

  Returns:
    Sorted, de-duplicated labels found outside `UPSTREAM_ACTION_LABELS` — empty when the
    section is absent or every label present is a recognised one.
  """
  # guard: no actions section at all — nothing to check
  if NoteHeading.ACTIONS not in body:
    return []
  section = body.split(NoteHeading.ACTIONS, 1)[1].split("\n#", 1)[0]
  labels = {
      match.group(1)
      for match in re.finditer(r"^- \[[ x]\] (.+)$", section, re.MULTILINE)
      if match.group(1) not in UPSTREAM_ACTION_LABELS
  }
  return sorted(labels)


def parse_tags(text: str) -> list[str]:
  """
  Read the `tags` list out of a note's frontmatter.

  Looks only inside the leading frontmatter block when the text carries one, and across the
  whole text otherwise. Accepts both the block and inline YAML list forms, returning members
  unquoted.

  Args:
    text: A note's full text (frontmatter plus body) or just its frontmatter block.

  Returns:
    Every member of the `tags` list, in file order; empty when the key is an inline `[]`,
    absent, or written with no members.
  """
  lines, fm_end = pilot_frontmatter.block(text)
  return pilot_frontmatter.read_list(lines if fm_end else text, _TAGS_KEY)


def render_request_body(
    *, unit_path: str, note_wikilink: str, reason: str, revision: str,
    added: list[str], modified: list[str], removed: list[str], skip_changed: list[str],
) -> str:
  """
  Render a Phase C request's body-only content.

  Carries only structural facts — the unit's own path, a link back to its note, why the request
  exists, and per-bucket path lists — never file contents or a rendered diff. The `## Material` section is the
  deterministic
  hook that closes the writer's context chain: the request travels to the writer whole (the
  review loop's own contract), so a concrete Read instruction with real paths, right in the
  body, replaces the writer having to infer the unit's location from the `- Note:` link plus a
  guess at directory layout.

  Args:
    unit_path: The unit's own directory, repo-relative (`_dispatch_request`'s own
      `str(unit_dir.resolve().relative_to(repo))`) — so `unit_path/source/` and
      `unit_path/processed/` are real Read targets from the repo root.
    note_wikilink: The unit note's own repo-relative wikilink target.
    reason: `UpstreamStatus.NEW` or `UpstreamStatus.DRIFTED` — why this request was opened.
    revision: Source commit SHA the diffed `source/` was synced from.
    added: Sorted paths present only in `source/`.
    modified: Sorted paths present in both with a changed content hash.
    removed: Sorted paths present only in `processed/`.
    skip_changed: Sorted paths whose skip-list hash differs between the two states.

  Returns:
    Naked markdown body text — no frontmatter — for `open_request.py`'s own opt-in transition
    to bring into the review loop.
  """
  def _bullets(paths: list[str]) -> str:
    # guard: nothing in this bucket — the placeholder line, not an empty section
    if not paths:
      return f"{_NONE_MARKER}\n"
    return "".join(f"- `{path}`\n" for path in paths)

  # the service-only header line block: what/why/where, no content
  lines = [
      f"{NoteHeading.REQUEST}\n",
      f"- Unit: `{unit_path}`\n",
      f"- Note: [[{note_wikilink}]]\n",
      f"- Reason: {reason}\n",
      f"- Revision: {revision}\n",
      "\n## Material\n"
      f"Before writing, Read the unit's material: `{unit_path}/{UnitDir.SOURCE}/` "
      f"(current upstream state) and `{unit_path}/{UnitDir.PROCESSED}/` "
      "(last processed snapshot).\n",
      "\n## Added\n", _bullets(added),
      "\n## Modified\n", _bullets(modified),
      "\n## Removed\n", _bullets(removed),
      "\n## Skipped changed\n", _bullets(skip_changed),
  ]

  # a drift request additionally carries a one-line, content-free essence of the change
  if reason == UpstreamStatus.DRIFTED:
    lines.append(
        f"\n## Summary\n{len(added)} added, {len(modified)} modified, "
        f"{len(removed)} removed, {len(skip_changed)} skipped files changed\n",
    )
  return "".join(lines)


def render_source_note(
    *, status: str, failures: int, error: str | None, last_success: str | None,
    invalid: list[tuple[str, str, str]] | None = None, refused_mounts: list[str] | None = None,
    lang: str = pilot_keys.LANG_EN,
) -> str:
  """
  Render one source's own repo-level folder-note: fetch status, the vault-unsafe
  directory names this tick refused, plus a live Dataview summary of every unit under it.

  The rendered text depends only on this function's own arguments (see module-level Decision
  comment above for why the Dataview block itself needs no unit-status input at all) — never on
  any UNIT's own current status, so the caller does not need to re-render this note just because
  a unit's status changed.

  Args:
    status: `UpstreamSourceStatus.OK` or `UpstreamSourceStatus.FAILING`.
    failures: Consecutive fetch-failure count this tick observed.
    error: The most recent fetch failure's own message; only rendered while `status` is
      `UpstreamSourceStatus.FAILING`.
    last_success: ISO date of the most recent successful fetch, or `None` before the first one.
    invalid: `(mount, unit_path, reason)` for every candidate directory this tick refused for a
      vault-unsafe name — never became a unit. Defaults to none refused.
    refused_mounts: Mount names whose `units` globs overlap this tick — rendered as a line each under
      the fetch-status section so the refusal is visible on the note, not only in the tick log.
      Defaults to none refused.

  Returns:
    Full note text: frontmatter, title, fetch-status section, invalid-names section, Dataview
    unit summary.
  """
  invalid = invalid or []
  refused_mounts = refused_mounts or []

  # both extra frontmatter lines are status-scoped, same convention as render_unit_note's own
  # postponed/request lines: the error only survives while failing, the success date only once
  # there has been one
  error_line = (
      f"{UpstreamSourceKey.FETCH_ERROR}: {json.dumps(error)}\n"
      if status == UpstreamSourceStatus.FAILING and error else ""
  )
  last_success_line = (
      f"{UpstreamSourceKey.FETCH_LAST_SUCCESS}: {last_success}\n" if last_success else ""
  )

  # assemble the fixed-order frontmatter block, with the two status-scoped lines spliced in
  frontmatter = (
      "---\n"
      f"{UpstreamSourceKey.FETCH_STATUS}: {status}\n"
      f"{UpstreamSourceKey.FETCH_FAILURES}: {failures}\n"
      f"{error_line}"
      f"{last_success_line}"
      f"{ICONIZE_ICON}: {_SOURCE_NOTE_ICON}\n"
      f'{ICONIZE_COLOR}: "{INTAKE_COLOR}"\n'
      "tags:\n"
      f"  - upstream/source/{status}\n"
      f"spec_role: {UpstreamRole.SOURCE}\n"
      "---\n"
  )

  # the human-readable status body under # Fetch status: the one-line fetch verdict, then one
  # bullet per overlap-refused mount
  status_body = (
      "_(ok)_" if status == UpstreamSourceStatus.OK else f"_(failing — {error or 'unknown error'})_"
  )
  for mount in sorted(refused_mounts):
    status_body += f"\n- `{mount}` — {_MOUNT_REFUSED_REASON}"

  # one bullet per refused directory, sorted for tick-to-tick stability; empty list reads
  # as the same none-marker every other list section in this module renders
  invalid_body = (
      "\n".join(f"- `{mount}/{unit_path}` — {reason}" for mount, unit_path, reason in sorted(invalid))
      if invalid else _NONE_MARKER
  )

  # the live Dataview summary — written once, never re-derived from unit state (see docstring)
  dataview = (
      f"{_DATAVIEWJS_FENCE}\n"
      "const folder = dv.current().file.folder;\n"
      "const units = dv.pages('\"' + folder + '\"')\n"
      f"  .where(p => p.spec_role === \"{UpstreamRole.UNIT}\")\n"
      "  .sort(p => p.spec_upstream_status, \"asc\");\n"
      "dv.table(\n"
      "  [\"Unit\", \"Status\", \"Request\"],\n"
      "  units.map(p => [p.file.link, p.spec_upstream_status ?? \"\", p.spec_upstream_request ?? \"\"]),\n"
      ");\n"
      "```\n"
  )

  # the body's fixed section order — fetch status, invalid names, then the unit summary; every
  # section carries its self-documenting explainer line under the heading
  sections = [
      _with_explainer(f"{NoteHeading.FETCH_STATUS}\n{status_body}\n", lang),
      _with_explainer(f"{NoteHeading.INVALID_NAMES}\n{invalid_body}\n", lang),
      _with_explainer(f"{NoteHeading.UNITS}\n{dataview}", lang),
  ]
  return frontmatter + "\n" + "\n".join(sections)
