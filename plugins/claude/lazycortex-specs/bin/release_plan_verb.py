"""
Logic behind the `lazycortex-specs release-plan` verb.

The verb is the product coordinator's hand on the release plan. `lines` prints the plan's text line by line, `write`
stores the conditions translated from it, `assign` stores the operator's answer about one asset, and `render` writes
what each planned release holds and waits for into `releases/releases.md`. Every form that writes makes its own
commit.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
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
import error_report  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_explainers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_plan  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_version  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import requires_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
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
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import (  # noqa: E402
    Gate, PluginErrorCause, PluginIncident, ReleaseKey, ReleasePlanKey, ReleasePlanText,
)
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_lockit import Lockit  # noqa: E402


_ENCODING = "utf-8"
_MD = ".md"
_TRUE = "true"
_SPEC_PATH_KEY = "spec_path"

# The bot identity every commit of the verb lands under
_AUTHOR = "lazy-spec.release-plan"

# The verb's forms
_LINES = "lines"
_WRITE = "write"
_ASSIGN = "assign"
_RENDER = "render"

# The command line's argument and option names
_FORM = "form"
_PRODUCT = "product"
_ASSET = "asset"
_OPTION_DIGEST = "--digest"
_OPTION_CONDITIONS = "--conditions"
_OPTION_RELEASE = "--release"
_OPTION_OUTSIDE = "--outside"
_FLAG = "store_true"

# The section of `releases.md` the verb owns: its heading, its owner tag and the markers around the rendered text
_HEADING = "# Release plan"
_TAG = "#protected/spec/release-plan"
_START = "<!-- spec:release-plan:start -->"
_END = "<!-- spec:release-plan:end -->"
_SECTION_RE = re.compile(
    rf"{re.escape(_HEADING)}\n{re.escape(_TAG)}\n{re.escape(_START)}\n.*?{re.escape(_END)}\n*", re.DOTALL)
# The heading the section is put in front of when the note does not carry it yet: the first one after `# Summary`
_NEXT_HEADING_RE = re.compile(r"(?<=\n)# (?!Summary\b)")

# The summary's fields
_STATUS = "status"
_REASON = "reason"
_REFUSED = "refused"
_DONE = "done"
_PATHS = "touched_paths"
_DIGEST = "digest"
_CURRENT = "current"
_SEARCHES = "searches"



def _is_closed(releases_dir: Path, number: int) -> bool:
  """
  Tell whether a release of a product was closed.

  Args:
    releases_dir: The product's releases folder.
    number: The release's number.

  Returns:
    True when the release's folder, in the releases folder or its archive, holds a note marked released.
  """
  for folder in ( releases_dir, releases_dir / ReleaseKey.ARCHIVE ):
    for width in ( ReleaseKey.SLUG_WIDTH, 0 ):
      name = str(number).zfill(width)
      note = folder / name / f"{name}{_MD}"
      if note.is_file():
        fm_values, _end = spec_frontmatter.parse(spec_paths.read_text(note))
        if str(fm_values.get(Gate.RELEASED, "")).strip().lower() == _TRUE:
          return True
  return False


def _find_all_records(repo: Path, owner_key: str, products: dict) -> list[dict]:
  """
  Collect the effective records of every product whose assets ship in an owner's releases.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    products: The products registry.

  Returns:
    The records of the owner and of the products nested in it, each with what it takes from its ancestors.
  """
  return [ resolve_product.effective_record(repo, key, products = products, catalog_guidelines = {})
           for key in sorted(products)
           if resolve_product.find_release_owner_key(repo, key, products = products) == owner_key ]


# waiver: the conditions arrive as decoded JSON of any shape; every value is narrowed before use
def _find_unknown_name(owner_root: Path, records: list[dict], conditions: object) -> str | None:
  """
  Find a rule that names an asset, a folder or a type the product does not have.

  Args:
    owner_root: The release owner's root folder.
    records: The effective records of the products whose assets ship in the owner's releases.
    conditions: The decoded conditions, of any shape.

  Returns:
    What is unknown; None when every named thing exists, or when the conditions are too malformed to tell.
  """
  # guard: a malformed shape is refused by the store itself, with its own reason
  if not isinstance(conditions, list):
    return None
  listed = [ entry.get(ReleasePlanKey.RULES) for entry in conditions if isinstance(entry, dict) ]
  rules = [ rule for group in listed if isinstance(group, list) for rule in group if isinstance(rule, dict) ]
  for rule in rules:
    # every asset the rule names must have its own note, found under the token the delta names the asset by,
    # whichever shelf it lies on
    excepted = rule.get(ReleasePlanKey.RULE_EXCEPT)
    tokens = [ rule.get(ReleasePlanKey.RULE_ASSET), *(excepted if isinstance(excepted, list) else []) ]
    for token in tokens:
      if isinstance(token, str) and ( token.endswith("/") or asset_shelves.locate(
          owner_root, owner_root / token / f"{Path(token).name}{_MD}") is None ):
        return f"no such asset: {token}"

    # so must the folder and the asset type, wherever among the owner's products the type is declared
    under = rule.get(ReleasePlanKey.RULE_UNDER)
    if isinstance(under, str) and ( ( folder := asset_shelves.locate(owner_root, owner_root / under) ) is None
                                    or not folder.is_dir() ):
      return f"no such folder: {under}"
    asset_type = rule.get(ReleasePlanKey.RULE_TYPE)
    if isinstance(asset_type, str) and \
        all(asset_types.resolve(asset_type, record) is None for record in records):
      return f"no such asset type: {asset_type}"
  return None


# waiver: the conditions arrive as decoded JSON of any shape; the store narrows them before any use
def write(repo: Path, owner_key: str, *, digest: str, conditions: object, products: dict) -> dict:
  """
  Store the conditions translated from a product's plan and queue the searches its features still owe.

  Notes:
    - The stored conditions are committed, together with the removal of every described release already closed.
    - A search that cannot be queued is reported as a warning to the core error ledger and fails nothing.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    digest: The digest `lines` printed with the text the conditions were translated from.
    conditions: The decoded conditions.
    products: The products registry.

  Returns:
    `{"status": "done", "touched_paths", "searches"}`, `searches` counting the queued jobs, or
    `{"status": "refused", "reason"}` with nothing written when the plan is gone or has changed since, or the
    conditions are malformed or name something the product does not have.

  Raises:
    ValueError: If the plan's stored conditions cannot be read.
    subprocess.CalledProcessError: If the commit fails; the written files are put back.
    OSError: If a file cannot be read or written.
  """

  # Domain(spec.lifecycle):
  # # The plan is read once per edit
  # The operator's text is read by a language model once after each edit and turned into conditions; the conditions
  # are what every later question is answered from. An asset approved long after that reading joins its release by
  # the same conditions, with no new reading. A reading of a text the operator has changed meanwhile is refused, and
  # so is one that names an asset, a folder or a kind the product does not have. A passage about a release that was
  # closed while the plan stood unread leaves the text on the first reading after it.

  owner_root = spec_paths.spec_content_root(repo) / products[owner_key][_SPEC_PATH_KEY]
  plan = release_plan.read_plan(repo, owner_key, owner_root)

  # guard: the conditions belong to the text the caller read, not to one edited since
  if plan is None or plan.digest != digest:
    return { _STATUS: _REFUSED, _REASON: "the plan is gone" if plan is None else "the plan has changed since" }

  # guard: a name the product does not have would silently match nothing
  if (unknown := _find_unknown_name(owner_root, _find_all_records(repo, owner_key, products),
                                    conditions)) is not None:
    return { _STATUS: _REFUSED, _REASON: unknown }

  # the conditions are stored, then the sections of releases already closed leave the text
  held = { path: path.read_bytes() if path.is_file() else None
           for path in ( plan.path, release_plan.state_path(repo, owner_key) ) }
  try:
    release_plan.write_conditions(repo, owner_key, owner_root, conditions)
    stored = release_plan.read_plan(repo, owner_key, owner_root)
    for planned in stored.releases if stored is not None else ():
      if _is_closed(owner_root / ReleaseKey.FOLDER, planned.release):
        release_plan.drop_release(repo, owner_key, owner_root, planned.release)
    release_version.commit_paths(spec_locator.query_repo_root(repo), list(held), author = _AUTHOR,
                                 subject = f"{_AUTHOR}: plan of {owner_key} read")
  except ValueError as error:
    _restore(held)
    return { _STATUS: _REFUSED, _REASON: str(error) }
  except BaseException:
    _restore(held)
    raise

  # the features approved before the product had a plan are searched for what they need now
  return { _STATUS: _DONE, _PATHS: [ path.relative_to(repo).as_posix() for path in held ],
           _SEARCHES: _queue_searches(repo, owner_key, products) }


def _restore(held: dict[Path, bytes | None]) -> None:
  """
  Put files back to what they held.

  Args:
    held: The files with their bytes; None for a file that did not exist.
  """
  for path, content in held.items():
    if content is None:
      path.unlink(missing_ok = True)
    else:
      path.write_bytes(content)


def _queue_searches(repo: Path, owner_key: str, products: dict) -> int:
  """
  Queue the search for needed assets of every feature of a product that still owes one, best-effort.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    products: The products registry.

  Returns:
    The number of searches queued.
  """
  queued = 0

  # a note's failure is one incident of its own, closed by the next search of that note that is queued or not owed
  for note in release_delta.find_all_live_notes(repo, owner_key, products = products).values():
    incident = f"{PluginIncident.REQUIRES_DISPATCH}{note.relative_to(repo).as_posix()}"
    try:
      queued += requires_dispatch.dispatch(repo, note) is not None
      error_report.resolve_marked(repo, incident)
    # waiver: best-effort boundary — the plan is already stored, so a search that cannot be queued is reported
    except (ValueError, RuntimeError, OSError) as error:
      error_report.report_marked_warning(repo, cause = PluginErrorCause.REQUIRES_DISPATCH_FAILED,
                                         incident = incident, detail = f"{error}")
  return queued


def assign(repo: Path, owner_key: str, token: str, release: int | None, *, products: dict) -> dict:
  """
  Store the operator's answer about where one asset goes, and commit it.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    token: The asset folder's path relative to the release owner's root.
    release: The release's number; None to leave the asset outside the plan.
    products: The products registry.

  Returns:
    `{"status": "done", "touched_paths"}`, or `{"status": "refused", "reason"}` with nothing written.

  Raises:
    subprocess.CalledProcessError: If the commit fails; the written file is put back.
    OSError: If a file cannot be read or written.
  """
  owner_root = spec_paths.spec_content_root(repo) / products[owner_key][_SPEC_PATH_KEY]

  # guard: an answer about an asset the product does not have would never apply
  if token not in release_delta.find_all_live_notes(repo, owner_key, products = products):
    return { _STATUS: _REFUSED, _REASON: f"no such unreleased asset: {token}" }

  # guard: a past release takes no asset any more
  if release is not None and release < release_delta.find_current_release(repo, owner_key, products = products):
    return { _STATUS: _REFUSED, _REASON: f"release {release} is already past" }

  # the answer, committed or put back
  state = release_plan.state_path(repo, owner_key)
  held = { state: state.read_bytes() if state.is_file() else None }
  try:
    release_plan.assign(repo, owner_key, owner_root, token, release)
    release_version.commit_paths(spec_locator.query_repo_root(repo), [ state ], author = _AUTHOR,
                                 subject = f"{_AUTHOR}: {token} assigned in {owner_key}")
  except ValueError as error:
    _restore(held)
    return { _STATUS: _REFUSED, _REASON: str(error) }
  except BaseException:
    _restore(held)
    raise
  return { _STATUS: _DONE, _PATHS: [ state.relative_to(repo).as_posix() ] }


def _render_wait(repo: Path, wait: release_delta.ReleaseWait, lang: str) -> str:
  """
  Render the line naming what an asset waits for.

  Args:
    repo: The settings root.
    wait: The wait.
    lang: The language of the note the line goes into.

  Returns:
    The nested list item.
  """
  key = ReleasePlanText.WAITS if wait.release is not None else ReleasePlanText.WAITS_UNPLANNED
  link = f"[[{spec_paths.build_wikilink_target(wait.needs, repo)}|{wait.needs.stem}]]"
  return "  - " + Lockit.text(key, lang).format(asset = link, release = wait.release, product = wait.owner_key)


def render_text(repo: Path, owner_key: str, lang: str, *, products: dict) -> str:
  """
  Render what each release of a product's plan holds and waits for.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key; the product keeps a plan.
    lang: The language of the note the text goes into.
    products: The products registry.

  Returns:
    The markdown text: one subsection per release, the current one first, with a line per asset and a nested line per
    awaited asset of another product. While the plan stands unread, only the current release is listed, after a line
    saying so.

  Raises:
    ValueError: If a plan's stored conditions cannot be read.
  """

  # Domain(spec.lifecycle):
  # # The product shows what each planned release holds
  # Beside the counts of its releases a product shows, for every release its plan describes and for the current one,
  # which assets are in it and which releases of other products they wait for. An asset that is not ready to ship
  # yet, because its starting document is not approved or a change has not reached its targets, is listed with that
  # remark. An asset another product's open release carries is shown there only, and a research asset nowhere,
  # because it ships nothing. A release past the current one that the plan does not describe is not shown. The text
  # is worked out from the plan's conditions, never written by hand.

  plan = release_delta.read_owner_plan(repo, owner_key, products = products)

  # one subsection per release, the current one first, then in the order of the numbers
  lines = [ Lockit.text(ReleasePlanText.NOT_READ, lang), "" ] if plan is not None and not plan.translated else []
  releases = release_delta.find_all_release_members(repo, owner_key, products = products)
  for number, members in releases.items():
    title = Lockit.text(ReleasePlanText.RELEASE, lang).format(release = number)
    lines += [ f"## {title}{Lockit.text(ReleasePlanText.CURRENT, lang) if number == min(releases) else ''}", "" ]

    # a line per asset, with what it waits for nested under it
    waits = release_delta.find_all_waits(repo, owner_key, members, products = products)
    for token, note in sorted(members.items()):
      remark = "" if release_delta.is_ready(repo, note, products = products) \
          else Lockit.text(ReleasePlanText.NOT_READY, lang)
      lines.append(f"- [[{spec_paths.build_wikilink_target(note, repo)}|{token}]]{remark}")
      lines += [ _render_wait(repo, wait, lang) for wait in waits if wait.token == token ]
    lines += [ "" ] if members else [ Lockit.text(ReleasePlanText.EMPTY, lang), "" ]
  return "\n".join(lines).rstrip()


def _apply_section(text: str, rendered: str | None) -> str:
  """
  Put the release plan section into a note's text, replace it, or take it out.

  Args:
    text: The note's whole text.
    rendered: The section's rendered body; None to take the section out.

  Returns:
    The new text; the note's content outside the section is kept, apart from the blank lines at the seam.
  """
  section = "" if rendered is None else f"{_HEADING}\n{_TAG}\n{_START}\n{rendered}\n{_END}\n\n"

  # an existing section is replaced where it stands
  if _SECTION_RE.search(text):
    return _SECTION_RE.sub(lambda _match: section, text, count = 1)

  # guard: nothing to take out
  if rendered is None:
    return text

  # a new one goes after the summary, or at the end of a note with no further heading
  _values, end = spec_frontmatter.parse(text)
  following = _NEXT_HEADING_RE.search(text, end)
  return f"{text[:following.start()]}{section}{text[following.start():]}" if following is not None \
      else f"{text.rstrip()}\n\n{section}"


def render(repo: Path, *, products: dict, catalog: dict) -> dict:
  """
  Bring the release plan section of every product's `releases.md` up to date, in one commit.

  Args:
    repo: The settings root.
    products: The products registry.
    catalog: The catalog-wide guidelines the registry was read with.

  Returns:
    `{"status": "done", "touched_paths"}`; the paths are empty when every section already reads so. A product whose
    plan is gone loses its section.

  Raises:
    ValueError: If a plan's stored conditions cannot be read.
    subprocess.CalledProcessError: If the commit fails; the written notes are put back.
    OSError: If a note cannot be read or written.
    ScaffoldRefusal: If a product with a plan has no `releases.md` and no template resolves for it.
  """
  planned = set(release_delta.find_all_planned_owners(repo, products))
  owners = { owner for key in products
             if (owner := resolve_product.find_release_owner_key(repo, key, products = products)) is not None }
  held: dict[Path, bytes | None] = {}
  try:
    for owner in sorted(owners):
      folder = spec_paths.spec_content_root(repo) / products[owner][_SPEC_PATH_KEY] / ReleaseKey.FOLDER
      note = folder / f"{ReleaseKey.FOLDER}{_MD}"

      # guard: a product with neither a plan nor a releases note has nothing to show
      if not note.is_file() and owner not in planned:
        continue
      before = note.read_bytes() if note.is_file() else None
      held[note] = before
      if before is None:
        scaffold_asset.ensure_group_note(repo, folder, asset_type = ReleaseKey.ASSET_TYPE, owner_key = owner,
                                         owner_record = products[owner], products = products,
                                         catalog_guidelines = catalog)

      # the section in the note's own language; a note that already reads so is left unwritten
      text = spec_paths.read_text(note)
      lang = note_explainers.lang_for_note(note, products = products, catalog_guidelines = catalog)
      rendered = render_text(repo, owner, lang, products = products) if owner in planned else None
      if (new := _apply_section(text, rendered)) != text:
        spec_paths.write_text_atomic(note, new)
      if note.read_bytes() == before:
        del held[note]

    # one commit carries every note that changed
    if held:
      release_version.commit_paths(spec_locator.query_repo_root(repo), list(held), author = _AUTHOR,
                                   subject = f"{_AUTHOR}: planned releases listed")
  except BaseException:
    _restore(held)
    raise
  return { _STATUS: _DONE, _PATHS: [ note.relative_to(repo).as_posix() for note in held ] }


def _read_lines(repo: Path, owner_key: str, products: dict) -> dict:
  """
  Read a product's plan the way its translation needs it.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    products: The products registry.

  Returns:
    `{"digest", "current", "lines"}`: the digest `write` takes, the current release's number, and the numbered
    non-empty lines; or a refusal when the product has no plan.

  Raises:
    ValueError: If the plan's stored conditions cannot be read.
  """
  plan = release_delta.read_owner_plan(repo, owner_key, products = products)

  # guard: no plan, nothing to translate
  if plan is None:
    return { _STATUS: _REFUSED, _REASON: f"{owner_key} has no release plan" }
  return {
      _DIGEST: plan.digest, _CURRENT: release_delta.find_current_release(repo, owner_key, products = products),
      _LINES: { str(number): line for number, line in enumerate(plan.lines, start = 1) },
  }


def main(argv: list[str]) -> int:
  """
  Read, translate or show a product's release plan from the command line.

  Notes:
    - Prints one JSON object on stdout; a failure is one line on stderr and no JSON.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    Exit code: 0 when done, 1 on a refusal or a failure.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs release-plan")
  forms = parser.add_subparsers(dest = _FORM, required = True)

  # the read form names the product; the write form adds the text's digest and the conditions as JSON
  forms.add_parser(_LINES).add_argument(_PRODUCT)
  write_form = forms.add_parser(_WRITE)
  write_form.add_argument(_PRODUCT)
  write_form.add_argument(_OPTION_DIGEST, required = True)
  write_form.add_argument(_OPTION_CONDITIONS, required = True)

  # the answer form names the asset and either a release or none; the render form takes nothing
  assign_form = forms.add_parser(_ASSIGN)
  assign_form.add_argument(_PRODUCT)
  assign_form.add_argument(_ASSET)
  target = assign_form.add_mutually_exclusive_group(required = True)
  target.add_argument(_OPTION_RELEASE, type = int, default = None)
  target.add_argument(_OPTION_OUTSIDE, action = _FLAG)
  forms.add_parser(_RENDER)
  args = parser.parse_args(argv)

  # every failure is one line on stderr
  try:
    result = _run(args)
  except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError,
          scaffold_asset.ScaffoldRefusal) as error:
    sys.stderr.write(f"release-plan: {type(error).__name__}: {error}\n")
    return 1
  print(json.dumps(result, ensure_ascii = False))
  return 1 if result.get(_STATUS) == _REFUSED else 0


def _run(args: argparse.Namespace) -> dict:
  """
  Run the form the command line names.

  Args:
    args: The parsed arguments.

  Returns:
    The form's result.

  Raises:
    ValueError: If the settings or a plan's stored conditions cannot be read, or `--conditions` is no JSON.
    RuntimeError: If the core CLI is needed and does not resolve.
    subprocess.CalledProcessError: If a commit fails.
    OSError: If a file cannot be read or written.
    ScaffoldRefusal: If a releases note is missing and no template resolves for it.
  """
  repo = spec_locator.query_settings_root()
  products, catalog = resolve_product.read_runtime_catalog(repo)
  if args.form == _RENDER:
    return render(repo, products = products, catalog = catalog)

  # guard: every other form works on the product that owns the releases
  owner = resolve_product.find_release_owner_key(repo, args.product, products = products) \
      if args.product in products else None
  if owner is None:
    return { _STATUS: _REFUSED, _REASON: f"no release owner above product {args.product!r}" }
  if args.form == _LINES:
    return _read_lines(repo, owner, products)
  if args.form == _WRITE:
    return write(repo, owner, digest = args.digest, conditions = json.loads(args.conditions), products = products)
  return assign(repo, owner, args.asset, args.release, products = products)
