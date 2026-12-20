"""
Logic behind the `lazycortex-specs materialize-proposal` and `migrate-proposal-sources` verbs — an asset born from an
expert's `[!asset-proposal]` callout, linked to the document its proposal stood in and woken.

`materialize-proposal` creates the asset the coordinator decided to materialize: the folder and its status note
alone, the note attributed to the proposal's document the way a request attributes the assets it spawns, its
`# Summary` line from the proposal's description, one commit, and a wake of the new asset's coordinator after it.
No document of the asset is seeded: its start document comes later, through the coordinator's own `Write` row.

`migrate-proposal-sources` finds the assets an earlier version materialized as a bare note with no link back to the
proposal's document, gives each that link, commits them, and wakes their coordinators.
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

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import apply_request  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import coordinator_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_commit  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
from spec_keys import (  # noqa: E402  # pylint: disable=import-error,wrong-import-position
    LEVEL_ROLES,
    AssetTypeKey,
    ReleaseKey,
    SpecKey,
    SpecValue,
)


_MD_SUFFIX = ".md"
_EXIT_OK = 0
_EXIT_NOTHING = 1
_EXIT_FAILED = 2
# The frontmatter keys a candidate is judged by
_SOURCE_REQUESTS_KEY = "spec_source_requests"
_DOC_TYPE_KEY = "spec_doc_type"
# The `# Summary` heading and the owner tag that opens its content
_SUMMARY_H1 = "# Summary"
_SUMMARY_TAG = "#protected/spec/summary"
# An HTML-comment explainer line the engine keeps under a section's tag
_EXPLAINER_RE = re.compile(r"^\s*<!--.*-->\s*$")
# Any H1 heading, the boundary of a section
_H1_RE = re.compile(r"^# \S")
# A wikilink, its target captured without the `#anchor` or `|display` tail
_WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")
# A document's first H1, its display title in a source bullet
_TITLE_RE = re.compile(r"(?m)^# (.+?)\s*$")
# Result keys
_OUTCOME_KEY = "outcome"
_OUTCOME_MATERIALIZED = "materialized"
_ERROR_KEY = "error"
_FOLDER_NOTE_KEY = "folder_note"
_SOURCE_KEY = "source"
_COMMIT_KEY = "commit"
_CONTAINERS_KEY = "containers"
_TOUCHED_KEY = "touched"
_FOUND_KEY = "found"
_NOTE_KEY = "note"
_SOURCES_KEY = "sources"
# The subjects of the two commits
_MATERIALIZE_SUBJECT = "docs({slug}): materialize proposal from {source}"
_MIGRATE_SUBJECT = "docs(specs): link materialized assets to their proposals"


class ProposalRefusal(Exception):
  """
  A materialization the verb refuses before writing anything.
  """


class ProposalAssets:
  """
  Assets materialized from experts' proposals: their creation, and the repair of those created without their source.
  """

  @staticmethod
  def materialize(repo_root: Path, product: str, kind: str, slug: str, *, source: Path, summary: str,
                  path: str = "", today: str | None = None) -> dict:
    """
    Create an asset from an expert's proposal, link it to the proposal's document, commit it, wake its coordinator.

    Guarantees:
      - The asset's folder holds its status note alone; no document of the asset is seeded.
      - The note's `spec_source_requests` and its `## Source requests` section both link the proposal's document.
      - The note's `# Summary` holds the summary text as its one line.
      - The note and every container note the scaffold touched land in one commit, and the coordinator of the new
        asset is woken only after that commit.
      - A refusal writes, commits and wakes nothing.

    Args:
      repo_root: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
      product: The key of the product the asset belongs to, which may differ from the product of the source.
      kind: The asset type.
      slug: The asset slug, naming its folder and its status note.
      source: The document the proposal stood in, absolute or relative to the settings root.
      summary: The proposal's description, written as the note's `# Summary` line.
      path: Folder under the product root overriding the type's `default_path`, or empty.
      today: Optional ISO date forwarded into the woken note's own `# History` line.

    Returns:
      `{"outcome": "materialized", "folder_note", "source", "commit", "containers"}`, every path relative to the
      settings root.

    Raises:
      ProposalRefusal: When the summary is empty, the source is no file, or the scaffold refuses the asset.
      subprocess.CalledProcessError: When the commit fails.
    """

    # Contract:
    # The asset's folder MUST hold its status note alone; the note MUST link the proposal's document in both
    # `spec_source_requests` and `## Source requests` and carry the summary as its `# Summary` line. The note and
    # every container the scaffold touched MUST land in one commit, and the wake MUST come only after it. A refusal
    # MUST write, commit and wake nothing.

    # the settings root every path is resolved against, and the proposal's document
    settings_root = spec_paths.require_settings_root(repo_root)
    source_path = source if source.is_absolute() else settings_root / source
    line = " ".join(summary.split())

    # guard: an asset with no description would be the bare note this verb exists to prevent
    if not line:
      raise ProposalRefusal("the proposal's summary is empty")

    # guard: an asset linked to no document leaves its writer nothing to read
    if not source_path.is_file():
      raise ProposalRefusal(f"the proposal's document is no file: {source}")

    # the folder and its note alone, under the product the proposal named
    try:
      result = scaffold_asset.scaffold(settings_root, product, kind, slug, path = path)
    except scaffold_asset.ScaffoldRefusal as refusal:
      raise ProposalRefusal(str(refusal)) from refusal
    note = settings_root / result[_FOLDER_NOTE_KEY]

    # the note linked to its source and given its summary, then committed with the containers above it
    ProposalAssets._attach_source(note, source_path, settings_root)
    ProposalAssets._write_summary(note, line)
    containers = [ settings_root / rel for rel in result.get(_CONTAINERS_KEY, []) ]
    done = note_commit.commit_paths(
        flip_gate.repo_root(note.parent), [ str(note), *( str(container) for container in containers ) ],
        subject = _MATERIALIZE_SUBJECT.format(slug = slug, source = source_path.name), repaint = True,
    )

    # the wake only once the asset is in history
    coordinator_dispatch.wake_materialized_assets(settings_root, [ note ], today = today)
    return {
        _OUTCOME_KEY: _OUTCOME_MATERIALIZED,
        _FOLDER_NOTE_KEY: note.relative_to(settings_root).as_posix(),
        _SOURCE_KEY: source_path.relative_to(settings_root).as_posix(),
        _COMMIT_KEY: done.sha,
        _CONTAINERS_KEY: [ container.relative_to(settings_root).as_posix() for container in containers ],
    }

  @staticmethod
  def find_unattributed(repo_root: Path) -> list[tuple[Path, list[Path]]]:
    """
    Find every asset materialized from a proposal as a bare note with no link to the proposal's document.

    Args:
      repo_root: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.

    Returns:
      Each such asset's status note with the authored documents outside its folder that link it, in path order.

    Raises:
      FileNotFoundError: When no settings file lies at or above `repo_root`.
      OSError: When a file cannot be read.
    """

    # Domain(spec.repair):
    # # A bare asset is traced back to the proposal it came from
    # An asset an earlier version created from an expert's proposal may be a bare note: nothing in its folder, no
    # request behind it, and no link to the document the proposal stood in. Such an asset is recognised by exactly
    # that: its folder holds no document, it names no source, and some document of another asset or release links
    # it — the link that replaced the proposal. That document is its source. A release or a product is never such an
    # asset, and a link from a note rather than a document does not count.

    # the settings root and every markdown file of the catalog, read once
    settings_root = spec_paths.require_settings_root(repo_root)
    texts = ProposalAssets._read_catalog(spec_paths.spec_content_root(settings_root))

    # the bare, unattributed asset notes, and the authored documents that may link them
    bare = [ path for path, text in texts.items() if ProposalAssets._is_bare_asset(path, text, texts) ]
    authored = [ path for path, text in texts.items()
                 if spec_frontmatter.parse(text)[0].get(_DOC_TYPE_KEY, "").strip() ]
    by_name: dict[str, list[Path]] = {}
    for path, text in texts.items():
      if spec_frontmatter.parse(text)[0].get(SpecKey.ROLE, "").strip() == SpecValue.ROLE_STATUS:
        by_name.setdefault(path.stem, []).append(path)

    # each bare note with the documents outside its folder whose links resolve to it
    found: list[tuple[Path, list[Path]]] = []
    for note in bare:
      sources = [ doc for doc in authored
                  if not doc.is_relative_to(note.parent)
                  and note in ProposalAssets._linked_notes(texts[doc], settings_root, by_name) ]
      if sources:
        found.append(( note, sources ))
    return found

  @staticmethod
  def migrate(repo_root: Path, *, dry_run: bool = False, today: str | None = None) -> dict:
    """
    Link every bare materialized asset to the documents that link it, commit them, and wake their coordinators.

    Guarantees:
      - Each found note gets every one of its sources in both `spec_source_requests` and `## Source requests`.
      - Every attributed note lands in one commit, and their coordinators are woken only after it.
      - A dry run writes, commits and wakes nothing, and a second run finds nothing.

    Args:
      repo_root: The repository root, or any directory under the one holding `.claude/lazy.settings.json`.
      dry_run: When True, report what would change and write nothing.
      today: Optional ISO date forwarded into each woken note's own `# History` line.

    Returns:
      `{"found": [{"note", "sources"}], "touched": [...]}`, every path relative to the settings root; `touched` is
      empty on a dry run.

    Raises:
      FileNotFoundError: When no settings file lies at or above `repo_root`.
      OSError: When a file cannot be read or written.
      subprocess.CalledProcessError: When the commit fails.
    """

    # Contract:
    # Each found note MUST get every one of its sources in both projections; every attributed note MUST land in one
    # commit and be woken only after it. A dry run MUST write, commit and wake nothing, and a second run MUST find
    # nothing.

    # what the catalog holds, reported whatever the run does with it
    settings_root = spec_paths.require_settings_root(repo_root)
    found = ProposalAssets.find_unattributed(settings_root)
    result: dict = {
        _FOUND_KEY: [ {
            _NOTE_KEY: note.relative_to(settings_root).as_posix(),
            _SOURCES_KEY: [ doc.relative_to(settings_root).as_posix() for doc in sources ],
        } for note, sources in found ],
        _TOUCHED_KEY: [],
    }

    # guard: a dry run, or nothing to link, changes nothing
    if dry_run or not found:
      return result

    # every note linked to each of its sources, then all of them in one commit, then the wakes
    for note, sources in found:
      for doc in sources:
        ProposalAssets._attach_source(note, doc, settings_root)
    notes = [ note for note, _sources in found ]
    note_commit.commit_paths(flip_gate.repo_root(settings_root), [ str(note) for note in notes ],
                             subject = _MIGRATE_SUBJECT)
    coordinator_dispatch.wake_materialized_assets(settings_root, notes, today = today)
    result[_TOUCHED_KEY] = [ note.relative_to(settings_root).as_posix() for note in notes ]
    return result

  @staticmethod
  def _read_catalog(content_root: Path) -> dict[Path, str]:
    """
    Read every markdown file under the spec content root.

    Args:
      content_root: The spec content root.

    Returns:
      Each markdown file's text by path, in walk order.
    """
    # every markdown file of every folder, hidden folders left out
    texts: dict[Path, str] = {}
    for dirpath, dirnames, filenames in os.walk(content_root):
      dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
      for name in sorted(filenames):
        if name.endswith(_MD_SUFFIX):
          texts[Path(dirpath) / name] = spec_paths.read_text(Path(dirpath) / name)
    return texts

  @staticmethod
  def _is_bare_asset(path: Path, text: str, texts: dict[Path, str]) -> bool:
    """
    Check whether a file is an ordinary asset's status note with no document beside it and no source named.

    Args:
      path: The markdown file.
      text: Its text.
      texts: Every markdown file of the catalog, by path.

    Returns:
      True for the status note of an asset that is neither a release nor a level note, whose folder holds no other
      markdown file and whose `spec_source_requests` is absent or empty.
    """
    # the note's own frontmatter, scalars and the source list
    values, end = spec_frontmatter.parse(text)
    role = values.get(SpecKey.ROLE, "").strip()

    # guard: only a status note named after its folder is an asset's note, and never a release's or a level's
    if (path.stem != path.parent.name or role != SpecValue.ROLE_STATUS or role in LEVEL_ROLES
        or values.get(AssetTypeKey.TYPE, "").strip() == ReleaseKey.ASSET_TYPE):
      return False

    # bare means nothing else in its folder and no source behind it
    siblings = [ other for other in texts if other.parent == path.parent and other != path ]
    return not siblings and not spec_frontmatter.read_list(text[:end], _SOURCE_REQUESTS_KEY)

  @staticmethod
  def _linked_notes(text: str, settings_root: Path, by_name: dict[str, list[Path]]) -> set[Path]:
    """
    Resolve every wikilink of a document to the file it names.

    Args:
      text: The document's text.
      settings_root: The settings root wikilinks resolve against.
      by_name: Every status note of the catalog, by its file stem.

    Returns:
      The files the links name: a vault-relative or content-root-relative target, or a bare name only one status
      note carries.
    """
    # each target resolved the way Obsidian does, a bare name falling back to the one note of that name
    linked: set[Path] = set()
    for match in _WIKILINK_RE.finditer(text):
      target = match.group(1).strip().removesuffix(_MD_SUFFIX)
      resolved = spec_paths.resolve_wikilink(target, settings_root)
      if resolved.is_file():
        linked.add(resolved)
      elif "/" not in target and len(by_name.get(target, [])) == 1:
        linked.add(by_name[target][0])
    return linked

  @staticmethod
  def _attach_source(note: Path, source: Path, settings_root: Path) -> None:
    """
    Link a status note to a document in both `spec_source_requests` and `## Source requests`.

    Args:
      note: The asset's status note.
      source: The document the asset came from.
      settings_root: The settings root the link is built against.
    """

    # Decision: a proposal's document rides the request attribution, not a key of its own — the review dispatch,
    # `seed-doc` and the coordinator's own context already read `spec_source_requests`, so the writer of the start
    # document reads the proposal's document first-hand with no consumer config to change

    # the source's own title glosses the link
    title = _TITLE_RE.search(spec_paths.read_text(source))
    apply_request.FolderNote.append_source_request(
        note, spec_paths.build_wikilink_target(source, settings_root),
        title.group(1) if title else source.stem,
    )

  @staticmethod
  def _write_summary(note: Path, line: str) -> None:
    """
    Write a status note's `# Summary` as one line under its tag and explainer.

    Args:
      note: The asset's status note.
      line: The summary line.
    """
    # the section's head kept, every content line of it replaced by the one line
    lines = spec_frontmatter.split_lines(spec_paths.read_text(note))
    start = lines.index(_SUMMARY_H1)
    end = next(( idx for idx in range(start + 1, len(lines)) if _H1_RE.match(lines[idx]) ), len(lines))
    head = [ lines[start] ]
    rest = lines[start + 1:end]
    while rest and ( rest[0].strip() == _SUMMARY_TAG or _EXPLAINER_RE.match(rest[0]) ):
      head.append(rest.pop(0))
    section = [ *head, line, *([ "" ] if end < len(lines) else []) ]
    spec_paths.write_text_atomic(note, "\n".join([ *lines[:start], *section, *lines[end:] ]) + "\n")


def main_materialize(argv: list[str]) -> int:
  """
  Run `materialize-proposal` from the command line and print its result as JSON.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    0 on a materialized asset, 2 on a refusal or a failure.
  """
  # the verb's arguments
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs materialize-proposal")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("product")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("kind")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("slug")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--source", required = True, type = Path)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--summary", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--path", default = "")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--today", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a refusal and any failure leave as exit 2 with the reason on stdout
  try:
    result = ProposalAssets.materialize(
        spec_locator.query_settings_root(args.cwd), args.product, args.kind, args.slug, source = args.source,
        summary = args.summary, path = args.path, today = args.today,
    )
  # waiver: broad catch is the verb's boundary — every failure is reported as one JSON line and exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    print(json.dumps({ _ERROR_KEY: str(error) }, ensure_ascii = False))
    return _EXIT_FAILED

  # the result as one JSON line
  print(json.dumps(result, ensure_ascii = False))
  return _EXIT_OK


def main_migrate(argv: list[str]) -> int:
  """
  Run `migrate-proposal-sources` from the command line and print its result as JSON.

  Guarantees:
    - With `--check` the verb writes nothing and exits 0 when at least one asset would be linked, 1 when none would.
    - Any failure exits 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  Args:
    argv: Command-line arguments after the verb name.

  Returns:
    Exit code: with `--check`, 0 when an asset would be linked and 1 when none would; 0 otherwise; 2 on any failure.
  """

  # Contract:
  # With `--check` the verb MUST write nothing and exit 0 when at least one asset would be linked, 1 when none would;
  # any failure MUST exit 2, so a migration step's `applies_when` predicate never reads a failure as an answer.

  # the verb's flags
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs migrate-proposal-sources")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--dry-run", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--check", action = "store_true")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--cwd", default = None)
  args = parser.parse_args(argv)

  # a check runs dry; any failure exits 2, so no flag ever reads a failure as an answer
  try:
    result = ProposalAssets.migrate(spec_locator.query_settings_root(args.cwd), dry_run = args.dry_run or args.check)
  # waiver: broad catch is the boundary of the migration step's `applies_when` predicate, which reads exit 1 as
  # "nothing to do"; an uncaught error would exit 1 too, so every failure must leave as exit 2
  except Exception as error:  # pylint: disable=broad-exception-caught
    sys.stderr.write(f"migrate-proposal-sources: {error!r}\n")
    return _EXIT_FAILED

  # the result as one JSON line; a check answers through its exit code
  print(json.dumps(result, ensure_ascii = False))
  if args.check:
    return _EXIT_OK if result[_FOUND_KEY] else _EXIT_NOTHING
  return _EXIT_OK



def main(argv: list[str]) -> int:
  """
  Route the module's two verbs when it runs on its own.

  Args:
    argv: Command-line arguments: the verb name, then its own arguments.

  Returns:
    The verb's exit code; 2 for an unknown or missing verb.
  """
  # the verb picks its own entry
  verbs = { "materialize-proposal": main_materialize, "migrate-proposal-sources": main_migrate }

  # guard: an unknown or missing verb is a usage failure
  if not argv or argv[0] not in verbs:
    sys.stderr.write(f"usage: proposal_assets.py ({' | '.join(verbs)}) ...\n")
    return _EXIT_FAILED
  return verbs[argv[0]](argv[1:])


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
