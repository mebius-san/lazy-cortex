"""
Registration of a design-only product in the catalog, and the `lazycortex-specs spawn-product` verb over it.

A spawned product gets its settings record, its folder, its level note and a seeded vision document.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterable


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import catalog_note  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import flip_gate  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import scaffold_asset  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from scaffold_asset import exit_logical  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from source_attribution import SourceAttribution, parse_frontmatter  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import LevelDoc  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_paths import require_plugin_cli, resolve_core_cli, spec_content_root  # noqa: E402
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from termination_hold import TerminationHold, WorkerTerminated  # noqa: E402


# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
DECODE_ERRORS = "replace"

# The settings file under a settings root.
SETTINGS_REL = Path(".claude") / "lazy.settings.json"

# The settings sections a registration reads or writes, and the keys of a product's record.
_PRODUCTS = "products"
_SPEC = "spec"
_SPEC_PATH = "spec_path"
_LANGUAGE = "language"
_ICON = "icon"
# The default explorer icon every registered product carries.
_ICON_PRODUCT = "LiPackage"

# The frontmatter key naming a note's role in the catalog.
_ROLE_KEY = "spec_role"
_MD_SUFFIX = ".md"
_PARENT_STEP = ".."

# The plugin whose own CLI seeds documents and scaffolds assets.
SPECS_CLI = "lazycortex-specs"
# The flag naming the repo a sibling CLI resolves settings against.
CWD_FLAG = "--cwd"
_SETTINGS_GET = "settings-get"
_SETTINGS_SET = "settings-set"
_SEED_DOC = "seed-doc"
_SEED_DOC_FLAG = "--doc"
# The `<name>:<type>` token seeding a level's own vision document.
_VISION_DOC_TOKEN = f"{LevelDoc.VISION}:system-vision"

# The result key of the level note, in the answer of the note's backfill and in this verb's own.
_NOTE_KEY = "note"
_VISION_KEY = "vision"
OUTCOME_KEY = "outcome"
OUTCOME_SUCCESS = "success"
COMMITTED_KEY = "committed"

# The bot identity and the subject of the verb's own commit.
_AUTHOR_NAME = "lazy-spec.spawn-product"
_AUTHOR_EMAIL = "lazy-spec.spawn-product@bot.invalid"
_SUBJECT = "spawn-product: register {key}"

# The exit code of a worker stopped by SIGTERM.
EXIT_TERMINATED = 143


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SourceLink:
  """
  Link to the document a decision came from, as the catalog records it.

  Attributes:
    wikilink: The document's wikilink target, relative to the checkout and without a suffix.
    title: The text the link is shown under.
  """

  wikilink: str
  title: str


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class SpawnedProduct:
  """
  What one registration left on disk.

  Attributes:
    folder: The product's folder in the catalog.
    note: The product's level note.
    vision: The product's vision document.
    is_attributed: Whether the vision document took the source link in this pass.
  """

  folder: Path
  note: Path
  vision: Path
  is_attributed: bool


def resolve_sibling_cli(name: str, repo: Path) -> Path:
  """
  Locate a required sibling plugin's CLI binary other than the core plugin's.

  Args:
    name: CLI filename (e.g. `lazycortex-specs`, `lazycortex-review`).
    repo: Repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    Absolute path to the resolved CLI binary.

  Raises:
    SystemExit: When no lookup stage carries the named CLI; the error names every stage searched.
  """
  try:
    return require_plugin_cli(name, repo)
  except RuntimeError as error:
    exit_logical(str(error))


def resolve_core(repo: Path) -> Path:
  """
  Locate the core plugin's CLI binary.

  Args:
    repo: Repository root whose main checkout selects the install registry records the lookup may use.

  Returns:
    Absolute path to the resolved `lazycortex-core` binary.

  Raises:
    SystemExit: When no lookup stage carries the core CLI; the error names every stage searched.
  """
  try:
    return resolve_core_cli(repo)
  except RuntimeError as error:
    exit_logical(str(error))


def commit_or_exit(repo: Path, paths: Iterable[Path | str], *, subject: str, author_name: str, author_email: str,
                   repaint: bool) -> bool:
  """
  Commit exactly the given paths under a bot identity, or end the worker with the refusal.

  Args:
    repo: The repository root.
    paths: The paths to commit, absolute or repo-relative; a directory carries every file under it.
    subject: The commit subject.
    author_name: The git author name of the commit.
    author_email: The git author email of the commit.
    repaint: Whether the icon repaint of the markdown paths joins the commit.

  Returns:
    True when a commit was made, False when the paths held no change or there is no repository.

  Raises:
    SystemExit: With status 1 and a logical error on stdout, when the commit fails or git cannot be run.
  """
  try:
    return flip_gate.commit_paths(repo, paths, subject = subject, author_name = author_name,
                                  author_email = author_email, repaint = repaint)

  # a failed commit leaves the tree dirty and would halt the daemon silently, so the run aborts loudly
  except subprocess.CalledProcessError as error:
    exit_logical(
        f"git commit failed: exit={error.returncode} stderr={os.fsdecode(error.stderr or b'').strip()[:240]}")

  # git that cannot be run at all fails the commit the same way, so the run aborts as loudly
  except OSError as error:
    # waiver: a stdlib exception carries no class_name accessor; its class name is the detail of the message
    exit_logical(f"git commit failed: {type(error).__name__}: {error}")


def _has_spec_note(folder: Path) -> bool:
  """
  Report whether a folder holds a folder-note the spec tree already owns.

  Any `spec_role` at all claims the folder: a level note names another product, and a
  `status` note names an asset whose folder a product may not sit on top of. A folder-note
  carrying no role is a plain group folder — operator-zone ground a nested product spawns onto.

  Args:
    folder: The candidate product directory; it need not exist.

  Returns:
    True when `<folder>/<folder.name>.md` exists and carries any `spec_role` value.
  """
  note = folder / f"{folder.name}{_MD_SUFFIX}"

  # guard: no folder-note at all — nothing claims the folder
  if not note.is_file():
    return False
  fm, _end = parse_frontmatter(note.read_text(encoding = "utf-8"))
  return bool(fm.get(_ROLE_KEY))


def require_spec_path(key: str, spec_path: str) -> None:
  """
  Refuse a product path that is not a plain path below the content root.

  Args:
    key: The product compound-key, named in the refusal.
    spec_path: The product's spec directory as the caller gave it.

  Raises:
    SystemExit: When the path is empty, absolute, or steps out of the content root.
  """
  path = PurePosixPath(spec_path)

  # guard: a product folder outside the content root belongs to no catalog
  if not path.parts or path.is_absolute() or _PARENT_STEP in path.parts:
    exit_logical(f"spawn-product '{key}': path '{spec_path}' is not a path below the content root")


# ----------------------------------------------------------------------------------------
class ProductSpawner:
  """
  Registrar of design-only products in one catalog.

  Responsibilities:
    - Refuse a product the registry or the disk cannot take, before anything is written.
    - Give an accepted product its settings record, its folder, its level note and its vision document.

  Attributes:
    repo: The checkout the catalog lies in.
    settings_root: The directory whose `.claude/lazy.settings.json` registers the products.
    specs_cli: The path of the `lazycortex-specs` CLI that seeds the documents.
    settings_written: Whether a settings section was persisted, so the settings file joins the commit.
  """

  def __init__(self, repo: Path, settings_root: Path, specs_cli: Path) -> None:
    """
    Open the registry of one catalog.

    Args:
      repo: The checkout the catalog lies in.
      settings_root: The directory whose settings file registers the products.
      specs_cli: The path of the `lazycortex-specs` CLI.
    """
    self.repo = repo
    self.settings_root = settings_root
    self.specs_cli = specs_cli
    self.settings_written = False

  def _read_settings_section(self, section: str) -> dict:
    """
    Read one tracked section of the consumer's settings through the `lazycortex-core` CLI.

    Args:
      section: Top-level settings section name.

    Returns:
      The section's tracked content, empty when the section itself holds no object; a section
      the CLI cannot produce aborts the run instead of returning.

    Raises:
      SystemExit: When the `lazycortex-core` sibling CLI cannot be resolved, or the CLI exits
        non-zero, or its output is not JSON.
    """
    res = subprocess.run(
        [ sys.executable, str(resolve_core(self.repo)), _SETTINGS_GET, section,
          CWD_FLAG, str(self.settings_root) ],
        cwd = str(self.repo), capture_output = True, text = True, check = False, encoding = "utf-8",
        errors = DECODE_ERRORS,
    )

    # guard: the section is unreadable — abort rather than enact against guessed content
    if res.returncode != 0:
      exit_logical(f"settings-get {section} failed: exit={res.returncode} "
                   f"stderr={res.stderr.strip()[:240]}")

    # the section as JSON, refused outright when the CLI printed anything else
    try:
      loaded = json.loads(res.stdout or "{}")
    except json.JSONDecodeError as error:
      exit_logical(f"settings-get {section} returned malformed JSON: {error}")
    return loaded if isinstance(loaded, dict) else {}

  def _write_settings_section(self, section: str, value: dict) -> None:
    """
    Persist one tracked settings section through the `lazycortex-core` CLI.

    Args:
      section: Top-level settings section name.
      value: Whole section content to store; surrounding sections stay untouched.

    Raises:
      SystemExit: When the `lazycortex-core` sibling CLI cannot be resolved, or the
        `settings-set` CLI exits non-zero.
    """
    res = subprocess.run(
        [ sys.executable, str(resolve_core(self.repo)), _SETTINGS_SET, section,
          CWD_FLAG, str(self.settings_root) ],
        input = json.dumps(value), cwd = str(self.repo),
        capture_output = True, text = True, check = False, encoding = "utf-8", errors = DECODE_ERRORS,
    )

    # guard: a failed write leaves the enactment half-done, so it aborts the whole run
    if res.returncode != 0:
      exit_logical(f"settings-set {section} failed: exit={res.returncode} "
                   f"stderr={res.stderr.strip()[:240]}")

    # the settings file changed, so it must reach this pass's commit pathspec
    self.settings_written = True

  def _is_language_inherited(self, ancestor_key: str | None) -> bool:
    """
    Report whether a product spawned under `ancestor_key` already inherits a language.

    Args:
      ancestor_key: The nearest enclosing product's compound-key, or None at the top level.

    Returns:
      True when that ancestor's effective record supplies a non-empty `language`.
    """
    # guard: no product encloses the new one — there is nothing to inherit from
    if ancestor_key is None:
      return False
    inherited = resolve_product.effective_record(self.settings_root, ancestor_key).get(_LANGUAGE)
    return isinstance(inherited, str) and bool(inherited)

  def _register(self, key: str, spec_path: str) -> None:
    """
    Write a spawned product's settings record, refusing to claim a directory already in use.

    An existing directory refuses the registration only when it is somebody else's: a folder
    already carrying a folder-note with any `spec_role` is another product's level or another
    asset's status, and so is any occupied folder no registered product encloses. A folder
    inside a registered product's tree whose folder-note carries no role — a plain group
    folder — is that product's own ground, which a nested product spawns onto.

    A key already on record under the very same `spec_path` is re-applied as a no-op, leaving the
    recorded record as an operator may have edited it. Every refusal is raised before the first
    settings write. `language` is written only when no enclosing product already supplies one, and
    the saved record carries no `source` block and no empty asset-type or guideline
    placeholder keys.

    Args:
      key: The product compound-key the decision named.
      spec_path: The product's content-root-relative spec directory.

    Raises:
      SystemExit: When the key is on record under a different `spec_path`, when another key is
        already registered at this very `spec_path`, when its directory already carries a
        folder-note declaring any `spec_role` (another product's level note or an asset's
        status note), when its directory exists outside every registered product's tree, when
        the `lazycortex-core` sibling CLI cannot be resolved, when reading a settings section
        fails (a non-zero `settings-get` exit or malformed JSON output), or when persisting the
        product record fails (a non-zero `settings-set` exit).
    """

    # every refusal is raised here, before the registry is read for writing
    self.validate(key, spec_path)

    # the registry as it stands, and whatever it already records under this key
    products = self._read_settings_section(_PRODUCTS)
    recorded = products.get(key)

    # guard: a key already on record under the same path is re-applied idempotently, never rewritten
    if isinstance(recorded, dict) and recorded.get(_SPEC_PATH) == spec_path:
      return

    # the nearest registered product enclosing this path — the ancestor a nested product inherits
    # its effective record from; None at the top level
    ancestor_key, _ancestor = resolve_product.resolve_product_by_path(self.settings_root, spec_path)

    # the record carries no `source` block and no empty asset-type or guideline
    # placeholders: a spawn registers the spec tree only, and the settings are inherited from the
    # nearest declaring ancestor, so an empty one here would shadow what they declare
    record: dict = { _SPEC_PATH: spec_path }

    # Domain(spec.config):
    # # A nested product never shadows its ancestors' language
    # A product spawned by a decision is given the vault's own document language only when no
    # product enclosing it already supplies one. A nested product that carries no language of
    # its own keeps following the language its ancestors set, so a parent's choice reaches the
    # whole tree beneath it instead of being overridden by the vault default at each level.

    # the vault's own language, when it declares one; a vault that declares none leaves the key
    # absent, so the product keeps following whatever `spec.language` becomes
    language = self._read_settings_section(_SPEC).get(_LANGUAGE)
    if isinstance(language, str) and language and not self._is_language_inherited(ancestor_key):
      record[_LANGUAGE] = language

    # the product's default icon, then the registration itself written back to the settings
    record[_ICON] = _ICON_PRODUCT
    products[key] = record
    self._write_settings_section(_PRODUCTS, products)

  def validate(self, key: str, spec_path: str) -> None:
    """
    Refuse a `spawn-product` target the registry or the disk cannot take, writing nothing.

    A key already on record under the very same `spec_path` is accepted without further checks.
    Neither the settings nor the disk are touched.

    Args:
      key: The product compound-key the decision named.
      spec_path: The product's content-root-relative spec directory.

    Raises:
      SystemExit: When the key is on record under a different `spec_path`, when another key is
        already registered at this very `spec_path`, when its directory already carries a
        folder-note declaring any `spec_role` (another product's level note or an asset's
        status note), when its directory exists outside every registered product's tree, when
        the `lazycortex-core` sibling CLI cannot be resolved, or when reading a settings
        section fails (a non-zero `settings-get` exit or malformed JSON output).
    """

    # the registry as it stands, and whatever it already records under this key
    recorded = self._read_settings_section(_PRODUCTS).get(key)

    # guard: the key is already registered — only a matching path is accepted, as a no-op
    if isinstance(recorded, dict):
      # guard: the registry keeps the path the coordinators watch, the decision names the folder to
      # scaffold — a divergence would coordinate one tree and scaffold another, so it is never guessed
      if recorded.get(_SPEC_PATH) != spec_path:
        exit_logical(f"spawn-product '{key}': registered spec_path "
                     f"'{recorded.get(_SPEC_PATH)}' does not match the decision's path '{spec_path}'")
      return

    # the nearest registered product enclosing this path
    ancestor_key, ancestor = resolve_product.resolve_product_by_path(self.settings_root, spec_path)

    # guard: the path itself is already somebody's product root — a second key over the same tree
    # would give one folder two level notes and two coordinators, whatever the disk looks like
    if ancestor is not None and ancestor.get(_SPEC_PATH) == spec_path:
      exit_logical(f"spawn-product '{key}': path '{spec_path}' is already registered "
                   f"under the key '{ancestor_key}'")

    # the product's directory on disk, which the remaining guards inspect
    target = spec_content_root(self.settings_root) / spec_path

    # guard: a folder already carrying a spec folder-note of its own is taken — a level note
    # names another product, a status note names an asset; neither is ground a spawn may claim
    if _has_spec_note(target):
      exit_logical(f"spawn-product '{key}': path '{spec_path}' already carries a spec folder-note "
                   "and belongs to another product or asset")

    # guard: a fresh key must not claim a tree somebody else already put there; an existing
    # folder inside a registered product's own tree is that product's ground, not somebody else's
    if target.exists() and ancestor_key is None:
      exit_logical(f"spawn-product '{key}': path '{spec_path}' already exists on disk and belongs to "
                   "no registered product")

  def _seed_vision(self, key: str, note: Path) -> Path:
    """
    Seed a level note's own `vision.md` through the `seed-doc` CLI, skipping an existing one.

    Args:
      key: The product compound-key the document is seeded under.
      note: Absolute path to the product's level folder-note.

    Returns:
      Absolute path to the level's vision document.

    Raises:
      SystemExit: When the `seed-doc` CLI exits non-zero.
    """
    vision = doc_paths.locate(note.parent, LevelDoc.VISION)

    # guard: idempotent — an earlier attempt already seeded the document
    if vision.is_file():
      return vision

    # the vision seeded through the specs CLI, from the product's own template chain
    res = subprocess.run(
        [ sys.executable, str(self.specs_cli), _SEED_DOC, key,
          str(note.relative_to(self.settings_root)), _SEED_DOC_FLAG, _VISION_DOC_TOKEN,
          CWD_FLAG, str(self.settings_root) ],
        cwd = str(self.settings_root), capture_output = True, text = True, check = False, encoding = "utf-8",
        errors = DECODE_ERRORS,
    )

    # guard: an unseeded vision leaves the product without the first rung of its ladder
    if res.returncode != 0:
      exit_logical(f"seed-doc failed for product '{key}': exit={res.returncode} "
                   f"stderr={res.stderr.strip()[:240]}")
    return vision

  def spawn(self, key: str, spec_path: str, source: SourceLink | None = None) -> SpawnedProduct:
    """
    Register one product, leaving it with its level note and a seeded `vision.md`.

    Every refusal over the registry or the directory is raised before the first write.

    Guarantees:
      - Registering a key already on record under the same `spec_path` never rewrites its record, so a re-run never
        clobbers fields an operator has since edited.

    Notes:
      - Commits nothing.

    Args:
      key: The product compound-key the decision named.
      spec_path: The product's content-root-relative spec directory.
      source: The link recorded on the vision document as its source; None records nothing.

    Returns:
      What the registration left on disk.

    Raises:
      SystemExit: When the product key or its `spec_path` conflicts with an existing registration,
        when the directory already carries a folder-note declaring any `spec_role` (another
        product's level note or an asset's status note), when the directory exists outside
        every registered product's tree, when reading or persisting a settings section fails,
        when the `lazycortex-core` sibling CLI cannot be resolved, when the level note is
        refused, or when seeding the level's `vision.md` fails.
    """

    # Contract:
    # Registering a key already on record under the same `spec_path` NEVER rewrites the recorded product record,
    # so a re-run never clobbers fields an operator has since edited.

    # the product's settings record comes first, so every later write has a registered key
    self._register(key, spec_path)

    # the product's spec root on disk
    folder = spec_content_root(self.settings_root) / spec_path
    folder.mkdir(parents = True, exist_ok = True)

    # the product's level note, created or brought up to the level schema; a refused level note ends the run
    try:
      note = self.settings_root / catalog_note.backfill(self.settings_root, product = key, root = False)[_NOTE_KEY]
    except scaffold_asset.ScaffoldRefusal as refusal:
      scaffold_asset.exit_refused(refusal)

    # attribution on the document itself is the review trigger, exactly as an attach's is
    vision = self._seed_vision(key, note)
    is_attributed = source is not None \
        and SourceAttribution.ensure_source_request(vision, source.wikilink, source.title)
    return SpawnedProduct(folder = folder, note = note, vision = vision, is_attributed = is_attributed)


def main(argv: list[str]) -> int:
  """
  Register one product from the command line and print what was made as JSON.

  Guarantees:
    - The printed object names the product's level `note` and `vision` document relative to the settings root, and
      whether a commit was made as `committed`.
    - A refusal over the registry, the disk or the source document is raised before anything is written, with the
      JSON error object on stdout and exit 1.
    - A SIGTERM lets the registration and its commit finish; the process then ends with exit code 143 and one
      stderr line.

  Args:
    argv: Command-line arguments, excluding the program name: `--key` and `--path` of the product, `--source` with
      `--title` naming the document the product comes from, `--no-commit`, and `--cwd` naming a directory inside the
      repository; `--source` is relative to the settings root.

  Returns:
    Exit code: 0 when the product is registered, 143 when the worker was asked to stop.

  Raises:
    SystemExit: With code 2 when an argument is missing or unknown, with code 1 on a refusal.
    spec_paths.VaultRootError: When the content root cannot be resolved from the settings.
  """

  # Contract:
  # The printed object names the product's level `note` and `vision` document relative to the settings root, and
  # whether a commit was made as `committed`.

  # Contract:
  # A refusal over the registry, the disk or the source document is raised before anything is written, with the JSON
  # error object on stdout and exit 1.

  # Contract:
  # A SIGTERM lets the registration and its commit finish; the process then ends with exit code 143 and one stderr
  # line, never with a half-registered product.

  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs spawn-product")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--key", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--path", required = True)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--source", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--title", default = None)
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--no-commit", action = "store_true")
  parser.add_argument(CWD_FLAG, default = None)
  args = parser.parse_args(argv)

  # guard: a link needs both its target and its text
  if ( args.source is None ) != ( args.title is None ):
    # waiver: one-off human-facing message -- the usage error on stderr
    parser.error("--source and --title go together")

  # the catalog the product joins, and the document it comes from
  settings_root = spec_locator.query_settings_root(args.cwd).resolve()
  repo = spec_locator.query_checkout_toplevel(settings_root).resolve()
  require_spec_path(args.key, args.path)
  source = None
  if args.source is not None:
    document = ( settings_root / args.source ).resolve()

    # guard: a link to no document would be recorded for ever
    if not document.is_file() or not document.is_relative_to(repo):
      exit_logical(f"source document '{args.source}' does not exist")
    source = SourceLink(wikilink = document.relative_to(repo).with_suffix("").as_posix(), title = args.title)

  # the registration and its commit are one step a termination waits for
  spawner = ProductSpawner(repo, settings_root, resolve_sibling_cli(SPECS_CLI, repo))
  TerminationHold.install()
  try:
    with TerminationHold.hold():
      made = spawner.spawn(args.key, args.path, source)
      paths = [ made.folder, *( [ settings_root / SETTINGS_REL ] if spawner.settings_written else [] ) ]
      is_committed = not args.no_commit and commit_or_exit(
          repo, paths, subject = _SUBJECT.format(key = args.key),
          author_name = _AUTHOR_NAME, author_email = _AUTHOR_EMAIL, repaint = True)
  except WorkerTerminated as stop:
    sys.stderr.write(f"spawn-product: {stop}\n")
    return EXIT_TERMINATED

  # the answer names what the registration left on disk
  print(json.dumps({
      OUTCOME_KEY: OUTCOME_SUCCESS,
      _NOTE_KEY: made.note.relative_to(settings_root).as_posix(),
      _VISION_KEY: made.vision.relative_to(settings_root).as_posix(),
      COMMITTED_KEY: is_committed,
  }, ensure_ascii = False))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
