"""
Job-dispatch support primitives shared by `lazycortex-specs`' own dispatch workers.

Primitives for queueing, retiring and cancelling jobs through the `lazycortex-core` CLI — the § 1c inter-plugin
boundary contract in `dev.plugin-boundaries.md` — and for assembling a dispatch bundle's reference files: its
guideline files, named through core's guideline resolution, and its decisions registries, per
`spec-decisions-design.md` § "How decisions are read". Every bundle gets both decisions registries regardless of
the dispatched role. No Python import of `lazycortex-core` internals.
"""
from __future__ import annotations

import argparse
import json
import os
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
import doc_parts  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
from spec_keys import PlanReview  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# ----------------------------------------------------------------------------------------
class WireKey:
  """
  Top-level keys of the `lazycortex-core dispatch-job` stdin bundle.

  Attributes:
    EXPERT: The dispatched expert's name.
    PAYLOAD: The job payload dict (`kind` / `role` / `request`).
    SOURCE: The list of `{"path": ...}` entries naming the repo-relative source files the expert reads in place.
    CONTEXT: The list of `{"path": ...}` entries naming the repo-relative context files the expert reads in place.
    PROTOCOLS: The protocol references the expert reads on top of the dispatching routine's own.
    INHERIT_PROTOCOLS: The switch that leaves the dispatching routine's protocols out of the job when false.
    RESULT: The list of `{"path": "result/<name>"}` entries naming the expected result files.
    PATH: The key of one `source` / `context` / `result` entry that names its path.
    REF: The key of one `protocols` entry written as an object, naming its protocol reference.
    EMBED: The mark on a `source` / `context` entry or a `protocols` object whose text opens the expert's first
      message instead of being only named.
    DEDUP_KEY: The dedup key guarding against a repeat dispatch.
    JOB_ID: The queued job's id, as returned by the CLI.
    STATUS: The dedup-hit token the CLI echoes back on its own response instead of a fresh
      `queue_path` (absent on a fresh dispatch); mirrored file-wise from `lazycortex-core`'s
      `JobStatus.ALREADY_QUEUED` per `dev.plugin-boundaries.md` § 2a rather than imported.
  """

  # The dispatched expert's name.
  EXPERT = "expert"
  # The job payload dict (`kind` / `role` / `request`).
  PAYLOAD = "payload"
  # The list of `{"path": ...}` entries naming the repo-relative source files the expert reads in place.
  SOURCE = "source"
  # The list of `{"path": ...}` entries naming the repo-relative context files the expert reads in place.
  CONTEXT = "context"
  # The protocol references the expert reads on top of the dispatching routine's own.
  PROTOCOLS = "protocols"
  # The switch that leaves the dispatching routine's protocols out of the job when false.
  INHERIT_PROTOCOLS = "inherit_protocols"
  # The list of `{"path": "result/<name>"}` entries naming the expected result files.
  RESULT = "result"
  # The key of one `source` / `context` / `result` entry that names its path.
  PATH = "path"
  # The key of one `protocols` entry written as an object, naming its protocol reference.
  REF = "ref"
  # The mark on a `source` / `context` entry or a `protocols` object whose text opens the expert's first message.
  EMBED = "embed"
  # The dedup key guarding against a repeat dispatch.
  DEDUP_KEY = "dedup_key"
  # The queued job's id, as returned by the CLI.
  JOB_ID = "job_id"
  # The dedup-hit token the CLI echoes back on its own response instead of a fresh `queue_path` (absent on a fresh
  # dispatch); mirrored file-wise from `lazycortex-core`'s `JobStatus.ALREADY_QUEUED` per `dev.plugin-boundaries.md`
  # § 2a rather than imported.
  STATUS = "status"



# ----------------------------------------------------------------------------------------
class PayloadKey:
  """
  Payload keys naming the files a job works by, beside its source and context.

  Attributes:
    GUIDELINES: Paths of the enabled plugins' canon for the role, then the product's role guidelines and its
      wildcard ones; each repo-relative or absolute into a plugin tree. Core cuts the files into pieces.
    DECISIONS: Repo-relative paths of the asset's own `decisions.md` followed by the owning
      product's, read in place.
  """

  # Paths of the enabled plugins' canon for the role, then the product's role guidelines and its wildcard ones; each
  # repo-relative or absolute into a plugin tree. Core cuts the files into pieces.
  GUIDELINES = "guidelines"
  # Repo-relative paths of the asset's own `decisions.md` followed by the owning product's.
  DECISIONS = "decisions"


# Mirrored dedup-hit status token from `lazycortex-core`'s `constants.JobStatus.ALREADY_QUEUED`,
# read file-wise off the wire response per `dev.plugin-boundaries.md` § 2a.
ALREADY_QUEUED_STATUS = "already-queued"


# ----------------------------------------------------------------------------------------
class _SettingsKey:
  """
  Keys read from `.claude/lazy.settings.json` while resolving guidelines.

  Attributes:
    GUIDELINES: A product record's `guidelines` dict.
    WILDCARD_ROLE: The guidelines role key that applies to every dispatched role.
  """

  # A product record's `guidelines` dict.
  GUIDELINES = "guidelines"
  # The guidelines role key that applies to every dispatched role.
  WILDCARD_ROLE = "*"


# How a subprocess's undecodable output bytes are read: replaced, so odd output never raises.
_DECODE_ERRORS = "replace"

# Product-record key holding a product's vault-relative spec-content path, per this bin/ tree's
# own per-file small-constant convention (see `gate_tick.write_fm_list`'s docstring) — mirrors
# `resolve_product.py`'s own private `_SPEC_PATH_KEY` rather than importing it.
_SPEC_PATH_KEY = "spec_path"

# `decisions.md` is the on-disk filename at both asset and product level (spec-decisions-design.md
# § "Storage"); the manifest names each registry by its own repo-relative path, and the asset's
# own always precedes the product's, so the shared basename never needs disambiguating.
_DECISIONS_FILENAME = "decisions.md"

_SETTINGS_REL = Path(".claude") / "lazy.settings.json"
_REPO_ROOT_ENV = "LAZY_REPO_ROOT"
_DISPATCH_VERB = "dispatch-job"
_CONSUME_VERB = "consume-job"
# The core job store under the repository root, a bundle's request file and the dedup key the request carries, and
# the marker files of a dead bundle and of one its owner let go; mirrored from core's job runtime, read file-wise
# only.
_JOBS_BASE = ".experts/.jobs"
_REQUEST_FILE = "request.json"
_REQUEST_DEDUP_KEY = "_dedup_key"
_DEAD_MARKER = "DEAD"
_SETTLED_MARKERS = ( "CONSUMED", "CANCELLED" )
_CANCEL_VERB = "cancel-job"
# The `cancel-job` response key reporting whether the job was cancelled.
_CANCELLED_KEY = "cancelled"
# The seconds a `cancel-job` call may take before the cancel counts as failed, so a hung CLI cannot stall a dispatch.
_CANCEL_TIMEOUT_S = 60
# The core verb that resolves a role's guideline entries, and the keys of its stdin request and stdout answer.
_GUIDELINES_VERB = "guidelines-resolve"
_DECLARED_KEY, _PATHS_KEY, _WARNINGS_KEY, _ERROR_KEY = "declared", "paths", "warnings", "error"
# The seconds a `guidelines-resolve` call may take before it counts as failed, so a hung CLI cannot stall a dispatch.
_GUIDELINES_TIMEOUT_S = 60
# The warning prefix naming a guideline entry that resolves to no file, core's own wording
_WARN_GUIDELINE_NOT_FOUND = "guideline not found: "


def load_settings(repo: Path) -> dict:
  """
  Read `<repo>/.claude/lazy.settings.json`.

  Args:
    repo: The repository root holding `.claude/lazy.settings.json`.

  Returns:
    Parsed settings dict, or `{}` when the file is absent, unreadable, not UTF-8 text, not JSON, or not a JSON
    object.
  """
  path = repo / _SETTINGS_REL

  # guard: no settings file — nothing to resolve against
  if not path.is_file():
    return {}

  # guard: a malformed file is treated the same as an absent one — every caller already has a fallback;
  # `ValueError` covers both a JSON syntax error and bytes that are not UTF-8 text
  try:
    settings = json.loads(path.read_text(encoding = "utf-8"))
  except (OSError, ValueError):
    return {}
  return settings if isinstance(settings, dict) else {}


def collect_guideline_paths(
    repo: Path, product_record: dict, role: str, *, asset_type: str = "") -> tuple[list[str], list[str]]:
  """
  Resolve the guideline files a job of one role reads: the enabled plugins' canon, then the product's role,
  asset-type and wildcard `"*"` guidelines.

  Per `products[<key>].guidelines` and `products[<key>].asset_types[<type>].guidelines`
  (`lazy-spec.config-protocol`), a declared entry that does not resolve is never a silent skip — it is surfaced
  as a warning string for the caller to log.

  Guarantees:
    - A declared guideline entry that does not resolve to a file is always reported in `warnings`, never silently
      dropped.
    - Paths come back with the enabled plugins' canon first, then role-specific, then the asset type's, then the
      wildcard set, with an entry already listed never repeated.
    - When the core resolver cannot be run or refuses, the declared repo paths that exist come back in declared
      order, every other declared entry is reported, and one more warning names the failure; nothing is invented.

  Args:
    repo: The repository root the declared guideline paths are relative to.
    product_record: The owning product's settings record, or `{}` when none was resolved.
    role: The dispatched job's role token — selects `guidelines[role]` in the config and the plugins' canon.
    asset_type: The dispatched asset's `spec_asset_type`, selecting the type's own guidelines;
      empty when the job is not about one asset.

  Returns:
    A `(paths, warnings)` pair: `paths` holds each guideline that resolves to a file, repo-relative or an absolute
    path into a plugin tree, in the order the guarantee states; `warnings` names every entry that does not.
  """

  # Contract:
  # A declared guideline entry that does not resolve to a file is never silently dropped; it is
  # always reported back in `warnings` for the caller to log.

  # Contract:
  # Paths MUST come back with the enabled plugins' canon first, then role-specific, then the asset type's own,
  # then the wildcard set, with an entry already listed never repeated. An entry is repo-relative or an absolute
  # path into a plugin tree.

  # Contract:
  # When the core resolver cannot be run or refuses, the answer holds only the declared repo paths that exist, in
  # declared order; every other declared entry is one not-found warning and one more warning names the failure. The
  # fallback never fabricates a path and never raises.

  # Domain(spec.dispatch):
  # # Guideline priority for a dispatched job
  # A job dispatched to work on a spec asset first follows the canon that the language plugins
  # enabled in the repository bring for the role it is playing, then the guidelines chosen for
  # that role, then the guidelines that belong to the kind of asset it works on whatever the
  # role — a content record's schema reaches its designer and its data writer alike — and
  # finally the guidelines that apply to every role no matter what it is doing: the plugins'
  # canon is the outermost layer, the universal rules are added last. A guideline a product
  # declares but that turns out not to exist on disk is never silently skipped; it is reported
  # as a gap, so a missing file gets noticed instead of quietly leaving the job less informed
  # than the product intended.

  # role-specific guidelines first, then the asset type's, then the wildcard set for every role
  guidelines_cfg = (product_record or {}).get(_SettingsKey.GUIDELINES) or {}
  declared = list(guidelines_cfg.get(role) or [])
  if asset_type:
    declared += asset_types.guidelines(asset_type, product_record or {})
  declared += list(guidelines_cfg.get(_SettingsKey.WILDCARD_ROLE) or [])

  # core prepends the plugins' canon for the role and resolves every entry
  return resolve_guideline_entries(repo, declared, role = role)


def resolve_guideline_entries(repo: Path, declared: list[str], *,
                              role: str | None = None) -> tuple[list[str], list[str]]:
  """
  Resolve guideline entries through core, with the enabled plugins' canon for a role when one is given.

  Guarantees:
    - An entry that does not resolve to a file is always reported in `warnings`, never silently dropped.
    - With `role`, the enabled plugins' canon for it comes first; without, the answer holds the declared entries
      alone, and no plugin's canon is ever added.
    - When the core resolver cannot be run or refuses, the declared repo paths that exist come back in declared
      order, every other declared entry is reported, and one more warning names the failure; nothing is invented.

  Args:
    repo: The repository root the declared guideline paths are relative to.
    declared: The guideline entries, each a repo-relative path or a `<plugin>:<name>` reference key, in order.
    role: The dispatched job's role token whose plugin canon comes first, or `None` for the declared entries alone.

  Returns:
    A `(paths, warnings)` pair: `paths` holds each entry that resolves to a file, repo-relative or an absolute path
    into a plugin tree, an entry already listed never repeated; `warnings` names every entry that does not.
  """

  # Contract:
  # An entry that does not resolve to a file is never silently dropped; it is reported in `warnings`. Without a
  # role no plugin's canon is added. When the core resolver cannot be run or refuses, the answer holds only the
  # declared repo paths that exist, in declared order; every other declared entry is one not-found warning and one
  # more warning names the failure. The fallback never fabricates a path and never raises.

  # core resolves every distinct entry, the canon first when a role is given
  entries = list(dict.fromkeys(declared))
  resolved, failure = _run_guidelines_resolve(repo, role, entries)
  if resolved is not None:
    return resolved

  # a path that doesn't resolve is a warning, never a silent drop; the failure itself is one more warning
  paths: list[str] = []
  warnings: list[str] = []
  for rel in entries:
    if (repo / rel).is_file():
      paths.append(rel)
    else:
      warnings.append(f"{_WARN_GUIDELINE_NOT_FOUND}{rel}")
  warnings.append(f"{_GUIDELINES_VERB} unavailable, plugin canon and keys left out: {failure}")
  return paths, warnings


def _run_guidelines_resolve(repo: Path, role: str | None,
                            declared: list[str]) -> tuple[tuple[list[str], list[str]] | None, str]:
  """
  Ask the core `guidelines-resolve` verb for the guideline files of a role.

  Args:
    repo: The repository root the verb resolves against.
    role: The dispatched job's role token, or `None` to resolve the declared entries alone.
    declared: The caller's guideline entries, in the caller's order.

  Returns:
    The verb's `(paths, warnings)` and an empty reason, or `None` and the reason the verb could not answer.
  """
  # a missing core plugin, an unstartable interpreter or a hung verb each end in a reason, never in a raise; the
  # declared paths are relative to `repo` (a nested settings root included), so core checks them there; no role
  # asks for the declared entries alone
  mode = [ "--role", role ] if role is not None else [ "--declared-only" ]
  try:
    cli = spec_paths.resolve_core_cli(repo)
    # waiver: stdlib subprocess idiom, the arguments are the wire contract
    proc = subprocess.run([ sys.executable, str(cli), _GUIDELINES_VERB, *mode, "--cwd", str(repo),
                            "--base", str(repo) ],
                          input = json.dumps({ _DECLARED_KEY: declared }), cwd = repo, capture_output = True,
                          text = True, check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
                          timeout = _GUIDELINES_TIMEOUT_S)
  # waiver: seam boundary — every way of not reaching the verb becomes the fallback's reason
  except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as error:
    return None, str(error)

  # the verb answers JSON on stdout; an unparsable answer reads as no answer
  try:
    answer = json.loads(proc.stdout)
  except json.JSONDecodeError:
    answer = None

  # guard: an answer that is no JSON object carries nothing to read
  if not isinstance(answer, dict):
    return None, f"exit={proc.returncode} stdout={proc.stdout.strip()!r} stderr={proc.stderr.strip()!r}"

  # guard: a refusal, or an answer whose lists are not lists of strings, is the verb's failure
  paths, warnings = answer.get(_PATHS_KEY), answer.get(_WARNINGS_KEY)
  if (proc.returncode != 0 or not isinstance(paths, list) or not isinstance(warnings, list)
      or not all(isinstance(item, str) for item in [ *paths, *warnings ])):
    return None, f"exit={proc.returncode} error={answer.get(_ERROR_KEY)!r}"

  # the verb's own answer, plugin canon included
  return (paths, warnings), ""


def collect_decisions_paths(repo: Path, asset_dir: Path | None, product_record: dict) -> list[str]:
  """
  Resolve the asset's and owning product's `decisions.md` registries to repo-relative paths.

  Every dispatched role receives the same decisions registries, regardless of role. The two
  files share a basename, so their order carries which is which: the asset's own registry
  always precedes the product's.

  Args:
    repo: The repository root the product's spec content root, and hence its `spec_path`, is resolved from.
    asset_dir: The asset's own folder holding its `decisions.md`, or `None` for a bundle with no
      owning asset (e.g. a product-level dispatch).
    product_record: The owning product's settings record, or `{}` when none was resolved.

  Returns:
    The repo-relative path of whichever registry resolved to an existing file, the asset's own
    first; a registry that does not exist yet is silently omitted.
  """

  # Domain(spec.dispatch):
  # # Decisions context for a dispatched job
  # Regardless of the role it is dispatched to play, every job working on a spec asset is given
  # the same decision history: the record kept at the asset's own level, and the one kept by
  # the product that owns it. The asset's own record always comes first, because the two files
  # share a name and their order is the only thing that says which is which; a level whose
  # record does not exist yet on disk is simply left out rather than treated as an error.

  # the asset level, when this bundle has an owning asset — asset_dir already IS the resolved
  # folder, never a token needing translation against a root
  paths: list[str] = []
  if asset_dir is not None:
    asset_decisions = doc_paths.locate(asset_dir, _DECISIONS_FILENAME)
    if asset_decisions.is_file():
      paths.append(str(asset_decisions.relative_to(repo)))

  # the product level mirrors the asset level, keyed off the product record's own spec_path —
  # spec_path is content-root-relative (resolve_product.py's own docstring: "vault-relative"),
  # not repo-root-relative, so it resolves against spec_paths.spec_content_root(repo) the same
  # way coordinator_dispatch.py's _resolve_product_note_path does, never bare `repo / spec_path`
  spec_path = (product_record or {}).get(_SPEC_PATH_KEY)

  # a product record with a usable spec_path — absent or malformed simply skips this half
  if isinstance(spec_path, str) and spec_path:
    product_decisions = doc_paths.locate(spec_paths.spec_content_root(repo) / spec_path, _DECISIONS_FILENAME)
    if product_decisions.is_file():
      paths.append(str(product_decisions.relative_to(repo)))

  # the asset's registry precedes the product's — the order is what tells the two same-named files apart
  return paths


def main_core_cli(argv: list[str]) -> int:
  """
  Run the `core-cli` verb: print the resolved `lazycortex-core` CLI path.

  Args:
    argv: Command-line arguments, excluding the program name; `--repo` names a directory inside the repository
      (default: `$LAZY_REPO_ROOT`, then the working directory); the lookup starts at the root of the checkout that
      directory sits in.

  Returns:
    Exit code: `0` with the absolute path on stdout, `1` with an `error:` line on stderr when no
    lookup stage finds the binary.
  """
  # waiver: argparse CLI signature, not a domain key
  parser = argparse.ArgumentParser(prog = "lazycortex-specs core-cli")
  # waiver: argparse CLI signature, not a domain key
  parser.add_argument("--repo", default = None)
  args = parser.parse_args(argv)

  # the resolver names every stage it searched in its message; the verb only prefixes it; the repo is the checkout
  # `--repo`, else `$LAZY_REPO_ROOT`, else the cwd sits in
  try:
    cli = spec_paths.resolve_core_cli(spec_locator.query_repo_root(args.repo))
  except RuntimeError as exc:
    sys.stderr.write(f"error: {exc}\n")
    return 1
  print(cli)
  return 0


def build_path_entries(paths: list[str]) -> list[dict[str, str]]:
  """
  Wrap repo-relative paths into the entries a bundle's `source` and `context` carry.

  Args:
    paths: The repo-relative paths, in the order they travel.

  Returns:
    One `{"path": ...}` entry per path, in the same order.
  """
  # one object per path — the shape every path entry has on the wire
  return [ { WireKey.PATH: path } for path in paths ]


def build_embedded_entries(paths: list[str]) -> list[dict[str, str | bool]]:
  """
  Wrap repo-relative paths into `source` or `context` entries whose file text opens the expert's first message.

  Args:
    paths: The repo-relative paths, in the order they travel.

  Returns:
    One `{"path": ..., "embed": true}` entry per path, in the same order.
  """
  # one object per path, each marked so its text reaches the expert without a read
  return [ { WireKey.PATH: path, WireKey.EMBED: True } for path in paths ]


def build_document_entries(repo: Path, paths: list[str], *, is_text: bool = False) -> list[dict[str, str | bool]]:
  """
  Wrap repo-relative paths into `source` or `context` entries, a document split into parts by its note.

  Guarantees:
    - The note of a split document is always marked as text, whether named or standing in a named folder.
    - A part that travels only because its document was named is never marked as text.

  Args:
    repo: The root the paths are relative to.
    paths: The repo-relative paths of files and folders, in the order they travel.
    is_text: Whether every named file opens the expert's first message as text.

  Returns:
    The entries, each path once, at its first position. The note of a split document always travels as text and its
    parts follow it by path; a folder is followed by the notes of the split documents in it, as text.

  Raises:
    OSError: When a document cannot be read.
  """

  # Contract:
  # The note of a split document, named here or standing in a named folder, is ALWAYS marked as text, whatever
  # `is_text` says.

  # Contract:
  # A part that travels because its document was named is named by path alone, never as text, whatever `is_text`
  # says.

  # Domain(spec.dispatch):
  # # A document in parts travels by its note
  # A job that needs a document split into parts is handed the text of its note, which says in one line what each
  # part holds, and the path of every part. The expert opens the parts its work needs and no others. This holds for
  # a document named by itself and for one that travels inside the folder of its asset.

  marks: dict[str, bool] = {}
  for path in paths:
    place = repo / path

    # a folder stays one path, with the notes of its split documents beside it
    if place.is_dir():
      marks.setdefault(path, False)
      marks.update({ note.relative_to(repo).as_posix(): True for note in doc_parts.list_split(place) })
      continue

    # a part with parts of its own is one more part, so only the document it belongs to travels as text
    is_whole = doc_paths.is_folder_form(place) and not doc_paths.read_owner(place)
    parts = doc_parts.list_parts(place) if is_whole else []
    marks[path] = marks.get(path, False) or bool(parts) or is_text
    for part in parts:
      marks.setdefault(part.relative_to(repo).as_posix(), False)
  return [ { WireKey.PATH: path, **({ WireKey.EMBED: True } if mark else {}) } for path, mark in marks.items() ]


def build_embedded_protocols(refs: list[str]) -> list[dict[str, str | bool]]:
  """
  Wrap protocol references into `protocols` entries whose text opens the expert's first message.

  A protocol written as a bare string is only handed over by name; the object form built here is not.

  Args:
    refs: The protocol references, in the order they travel.

  Returns:
    One `{"ref": ..., "embed": true}` entry per reference, in the same order.
  """
  # one object per reference, each marked so its text reaches the expert without a read
  return [ { WireKey.REF: ref, WireKey.EMBED: True } for ref in refs ]


def build_result_entries(names: list[str]) -> list[dict[str, str]]:
  """
  Wrap result filenames into the entries a bundle's `result` carries.

  Args:
    names: The plain filenames the expert is expected to fill.

  Returns:
    One `{"path": "result/<name>"}` entry per filename, in the same order.
  """
  # a result entry names its file the way a response does: under the result bucket
  return [ { WireKey.PATH: f"{WireKey.RESULT}/{name}" } for name in names ]


def core_dispatch_job(repo: Path, bundle: dict) -> dict:
  """
  Invoke `lazycortex-core dispatch-job` with a JSON bundle on stdin.

  Guarantees:
    - A returned answer always names a job: it is a JSON object whose job id is a non-empty string.

  Args:
    repo: The repository root passed to the CLI as `$LAZY_REPO_ROOT`, so it resolves settings
      and job storage against this repo rather than its own working directory.
    bundle: The dispatch-job wire bundle (see `WireKey`), serialized to stdin as JSON.

  Returns:
    The parsed answer from the CLI's stdout: a JSON object whose job id is a non-empty string. It carries a
    `warnings` list when core could not cut a guideline of the bundle into pieces.

  Raises:
    RuntimeError: When the CLI exits non-zero, or exits zero with valid JSON that is not an object or that carries
      no non-empty string job id.
    json.JSONDecodeError: When the CLI exits zero but its stdout is not valid JSON.
  """

  # Contract:
  # A returned answer always names a job: it is a JSON object whose job id is a non-empty
  # string. An exit-0 answer that is not an object, or carries no such id, raises
  # `RuntimeError`, so no caller ever tracks a job it cannot name.

  cli = spec_paths.resolve_core_cli(repo)
  env = os.environ.copy()
  env[_REPO_ROOT_ENV] = str(repo)

  # `check=False` so a non-zero exit is reported with the actual stdout/stderr below, rather
  # than losing that detail to a bare CalledProcessError
  proc = subprocess.run(
      [sys.executable, str(cli), _DISPATCH_VERB],
      input = json.dumps(bundle),
      capture_output = True,
      text = True,
      env = env,
      check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
  )
  if proc.returncode != 0:
    raise RuntimeError(
        f"lazycortex-core {_DISPATCH_VERB} exit={proc.returncode} "
        f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    )
  answer = json.loads(proc.stdout)

  # guard: an answer that is no JSON object names no job — the verb failed in all but its exit code
  if not isinstance(answer, dict):
    raise RuntimeError(f"lazycortex-core {_DISPATCH_VERB} answered no JSON object: stdout={proc.stdout!r}")
  job_id = answer.get(WireKey.JOB_ID)

  # guard: an answer that names no job gives the caller nothing to track
  if not isinstance(job_id, str) or not job_id:
    raise RuntimeError(f"lazycortex-core {_DISPATCH_VERB} answered without a job id: stdout={proc.stdout!r}")
  return answer


def read_answer_warnings(answer: dict) -> list[str]:
  """
  Read the warnings of a `dispatch-job` answer.

  Args:
    answer: Parsed answer of the `dispatch-job` command.

  Returns:
    The warnings; empty when the answer carries no list of them.
  """

  # an answer with nothing to tell carries no list
  told = answer.get(_WARNINGS_KEY)
  return [ str(warning) for warning in told ] if isinstance(told, list) else []


def cancel_job(repo: Path, expert: str, job_id: str) -> bool:
  """
  Cancel a queued or running job via `lazycortex-core cancel-job`, best-effort.

  Guarantees:
    - Returns within its own timeout, however long the CLI takes.

  Args:
    repo: The repository root the CLI resolves settings and its own binary against.
    expert: The job's dispatched expert name.
    job_id: The job's id.

  Returns:
    True when the CLI reported the job cancelled; False when it was not, or the CLI could not be resolved, run or
    understood.
  """
  # guard: rejects the cancel when the core CLI cannot be resolved
  try:
    cli = spec_paths.resolve_core_cli(repo)
  except RuntimeError:
    return False

  # the wire bundle is `{expert, job_id}` per the `cancel-job` CLI's published contract
  env = os.environ.copy()
  env[_REPO_ROOT_ENV] = str(repo)
  request = json.dumps({ WireKey.EXPERT: expert, WireKey.JOB_ID: job_id })
  try:
    proc = subprocess.run(
        [sys.executable, str(cli), _CANCEL_VERB],
        input = request,
        capture_output = True,
        text = True,
        env = env,
        timeout = _CANCEL_TIMEOUT_S,
        check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
    )
    answer = json.loads(proc.stdout)
  except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
    return False
  return proc.returncode == 0 and isinstance(answer, dict) and answer.get(_CANCELLED_KEY) is True


def coordinator_dedup_key(note: str) -> str:
  """
  Compose the dedup key of a note's coordinator job.

  Args:
    note: The note's repo-relative path.

  Returns:
    The key every coordinator job of that note is queued under.
  """
  return f"{note}:coordinator"


def retire_dead_jobs(repo: Path, expert: str, key_prefix: str) -> None:
  """
  Retire the dead jobs of an expert whose dedup key starts with a prefix, best-effort.

  A dead job stands in the core error ledger as an open incident until its bundle is retired, so a caller whose later
  job did the same work calls this to close the matter.

  Guarantees:
    - Never raises; a job that cannot be read or retired is left as it is.
    - Only a dead job that nobody retired or cancelled yet is touched.

  Args:
    repo: The repository root holding the job queue.
    expert: The expert the jobs ran under.
    key_prefix: What the dedup key of every job to retire starts with.
  """

  # Contract:
  # This call NEVER raises, and it touches only dead jobs nobody retired or cancelled yet. A job that cannot be read
  # or retired is left as it is.

  # every dead bundle of the expert; a store that cannot be listed holds nothing to retire
  try:
    bundles = [ bundle for bundle in (repo / _JOBS_BASE / expert).iterdir() if (bundle / _DEAD_MARKER).is_file()
                and not any((bundle / marker).exists() for marker in _SETTLED_MARKERS) ]
  except OSError:
    return

  # a request that cannot be read names no key, so its bundle is left alone
  for bundle in bundles:
    try:
      request = json.loads((bundle / _REQUEST_FILE).read_text(encoding = "utf-8"))
    except (OSError, ValueError):
      continue
    key = request.get(_REQUEST_DEDUP_KEY) if isinstance(request, dict) else None
    if isinstance(key, str) and key.startswith(key_prefix):
      consume_stale_job(repo, expert, bundle.name)


def consume_stale_job(repo: Path, expert: str, job_id: str) -> None:
  """
  Retire a finished-but-unconsumed job bundle via `lazycortex-core consume-job`, best-effort.

  A dedup hit whose `job_id` is already DONE (`ALREADY_QUEUED_STATUS` alongside a terminal
  marker) keeps blocking every future dispatch under the same dedup key until something calls
  `consume-job` on it — `expert_runtime.dispatch_job`'s own dedup scan documents a DONE-but-not-
  CONSUMED bundle as still active for matching purposes. The caller here has already recorded a
  warning of its own for the stale hit, so per the error-ledger contract this call is fire-and-
  forget: any failure (CLI unresolvable, hung or crashed subprocess) degrades to a silent no-op
  rather than raising, since the caller's own tick already succeeded and will simply retry the
  same key on the next tick.

  Guarantees:
    - Never raises; any failure to retire the bundle degrades to a silent no-op that the
      caller's next tick simply retries.

  Args:
    repo: The repository root the CLI resolves settings and its own binary against.
    expert: The stale bundle's dispatched expert name.
    job_id: The stale bundle's job id.
  """

  # Contract:
  # This call never raises: any failure to retire the bundle (an unresolvable CLI, a hung or
  # crashed subprocess) degrades to a silent no-op, leaving the retry to the caller's next tick.

  # guard: CLI unresolvable — nothing to retire against, degrade to a no-op
  try:
    cli = spec_paths.resolve_core_cli(repo)
  except RuntimeError:
    return

  # the wire bundle is `{expert, job_id}` per the `consume-job` CLI's published contract
  env = os.environ.copy()
  env[_REPO_ROOT_ENV] = str(repo)
  request = json.dumps({ WireKey.EXPERT: expert, WireKey.JOB_ID: job_id })

  # bounded by `PlanReview.START_TIMEOUT_S`, the same ceiling every other best-effort follow-up
  # subprocess in this plugin uses — a hung retirement must not stall the serial daemon loop
  try:
    subprocess.run(
        [sys.executable, str(cli), _CONSUME_VERB],
        input = request,
        capture_output = True,
        text = True,
        env = env,
        timeout = PlanReview.START_TIMEOUT_S,
        check = False, encoding = "utf-8", errors = _DECODE_ERRORS,
    )
  # waiver: fire-and-forget best-effort retirement per the error-ledger contract — any subprocess
  # failure (crash, timeout) degrades to a silent no-op, never raises
  except (OSError, subprocess.SubprocessError):
    pass
