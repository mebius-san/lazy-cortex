"""
Queue the search for the assets of other products a feature cannot work without.

The search runs for a feature with an approved start document in a product that keeps a release plan. The job reads
the document and the features of other release owners that are not released yet, and answers which of them the feature
needs. One search runs per feature at a time and is tracked in the runtime sidecar, on the feature's status note.
"""
from __future__ import annotations

import hashlib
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
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_types  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_dispatch  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import gate_tick  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import release_delta  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_job_markers  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_locator  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import AssetTypeKey, Gate, JobMarker, RequiresKey, Stage, StageKey  # noqa: E402


_ENCODING = "utf-8"
_TRUE = "true"
_FEATURE = "feature"

# The payload's fields
KIND = "kind"
CHECKED = "checked"
CANDIDATES = "candidates"
FINGERPRINT = "fingerprint"

# The number of hex digits of a document's digest
_FINGERPRINT_LEN = 16


def read_fingerprint(doc: Path) -> str:
  """
  Name a document's current text, its frontmatter left out, by a short digest.

  Args:
    doc: The existing document.

  Returns:
    The first 16 hex digits of the SHA-256 of the text.
  """
  text = spec_paths.read_text(doc)
  _values, end = spec_frontmatter.parse(text)
  return hashlib.sha256(text[end:].encode(_ENCODING)).hexdigest()[:_FINGERPRINT_LEN]


def _read_base_type(repo: Path, note: Path, products: dict) -> tuple[str, dict]:
  """
  Read the type an asset's type is an alias of, with the settings record it was resolved in.

  Args:
    repo: The settings root.
    note: The asset's status note.
    products: The products registry.

  Returns:
    The base type, or the asset's own type when it is no alias, and the owning product's effective record.

  Raises:
    ValueError: If the type's alias declaration is broken.
  """
  _key, record = resolve_product.effective_record_by_path(repo, note.relative_to(repo).as_posix(),
                                                          products = products, catalog_guidelines = {})
  asset_type = asset_types.type_of(note)
  return asset_types.alias_base(asset_type, record or {}) or asset_type, record or {}


def _find_all_candidates(repo: Path, owner_key: str, products: dict) -> list[str]:
  """
  List the features of other release owners that are neither released nor cancelled.

  Args:
    repo: The settings root.
    owner_key: The release owner whose own features are left out.
    products: The products registry.

  Returns:
    The repo-relative status notes, sorted.

  Raises:
    ValueError: If an asset's type declaration is broken.
  """
  owners = { resolve_product.find_release_owner_key(repo, key, products = products) for key in products }
  return sorted(
      note.relative_to(repo).as_posix()
      for owner in owners if owner is not None and owner != owner_key
      for note in release_delta.find_all_live_notes(repo, owner, products = products).values()
      if _read_base_type(repo, note, products)[0] == _FEATURE
  )


def dispatch(repo: Path, note: Path) -> str | None:
  """
  Queue the search for what a feature needs from other products, unless it is already answered or not due.

  Notes:
    - A queued search is tracked on the note in the job-marker sidecar.
    - A search still running for an older text of the document is cancelled and replaced.
    - Nothing is due for an asset that is no feature, is cancelled or released, has no approved start document, or
      belongs to a product without a release plan, and when no other product has an unreleased feature.

  Args:
    repo: The settings root.
    note: The asset's status note.

  Returns:
    The queued job's id; None when nothing was queued.

  Raises:
    ValueError: If the settings, a type declaration or the plan's stored conditions cannot be read.
    RuntimeError: If the core CLI does not resolve or refuses the dispatch.
    OSError: If the note, its start document or the job-marker sidecar cannot be read or written.
  """

  # Domain(spec.lifecycle):
  # # What a feature needs from other products is found once per approved text
  # When the starting document of a feature is approved, the features of other products are searched for the ones it
  # cannot work without. The search compares the approved text with every feature of another product that is neither
  # released nor abandoned, and its answer is kept with the feature. The same text is never searched twice; a changed
  # text that is approved again is searched anew, and the older search is dropped. Only a product that plans its
  # releases asks for the search, because only there does the answer decide when a release may start.

  # who owns the asset's releases, in the registry the runtime dispatches from
  products = resolve_product.read_runtime_products(repo)
  key, _own = resolve_product.resolve_product_by_path(repo, note.relative_to(repo).as_posix(), products = products)
  owner = resolve_product.find_release_owner_key(repo, key, products = products) if key is not None else None

  # guard: only a product that plans its releases needs the answer
  if owner is None or release_delta.read_owner_plan(repo, owner, products = products) is None:
    return None
  fm_values, _end = spec_frontmatter.parse(spec_paths.read_text(note))

  # guard: a feature that is out of play waits for nothing
  if any(str(fm_values.get(gate, "")).strip().lower() == _TRUE for gate in ( Gate.SPEC_CANCELLED, Gate.RELEASED )):
    return None
  base_type, record = _read_base_type(repo, note, products)

  # guard: only a feature with an approved start document is searched for
  start_name = asset_types.start_doc(str(fm_values.get(AssetTypeKey.TYPE, "")).strip(), record)[0]
  doc = doc_paths.locate(note.parent, start_name)
  if base_type != _FEATURE or not start_name or not doc.is_file() or \
      spec_frontmatter.parse(spec_paths.read_text(doc))[0].get(StageKey.STAGE) != Stage.APPROVED:
    return None

  # guard: the same text was already searched
  fingerprint = read_fingerprint(doc)
  if str(fm_values.get(RequiresKey.CHECKED_TEXT, "")).strip() == fingerprint:
    return None
  candidates = _find_all_candidates(repo, owner, products)

  # guard: with no unreleased feature elsewhere there is nothing to need
  if not candidates:
    return None

  # an older search still tracked on the note gives way to this one
  root = spec_locator.query_repo_root(repo)
  tracked = spec_job_markers.read(root, note)[JobMarker.REQUIRES_JOB]
  job_id = _queue(root, repo, doc, candidates, fingerprint)
  if isinstance(tracked, dict) and tracked[JobMarker.JOB_ID] != job_id:
    gate_dispatch.cancel_job(root, RequiresKey.EXPERT, tracked[JobMarker.JOB_ID])
    gate_dispatch.consume_stale_job(root, RequiresKey.EXPERT, tracked[JobMarker.JOB_ID])
  spec_job_markers.update(root, note, { JobMarker.REQUIRES_JOB: {
      JobMarker.DOC: doc.relative_to(root).as_posix(), JobMarker.EXPERT: RequiresKey.EXPERT,
      JobMarker.JOB_ID: job_id,
  } })
  return job_id


def _queue(root: Path, repo: Path, doc: Path, candidates: list[str], fingerprint: str) -> str:
  """
  Queue the search job through the core runtime.

  Args:
    root: The checkout root the job runs in.
    repo: The settings root the candidates are relative to.
    doc: The feature's start document.
    candidates: The status notes of the features the document is compared with, relative to `repo`.
    fingerprint: The digest of the document's text.

  Returns:
    The queued job's id.

  Raises:
    RuntimeError: If the core CLI does not resolve or refuses the dispatch.
  """
  # ref: dev.plugin-boundaries § 4 — the document is the one manifest entry; the candidates travel as paths
  checked = doc.relative_to(root).as_posix()
  bundle = {
      gate_dispatch.WireKey.EXPERT: RequiresKey.EXPERT,
      gate_dispatch.WireKey.PAYLOAD: {
          KIND: RequiresKey.KIND, CHECKED: checked, FINGERPRINT: fingerprint,
          CANDIDATES: [ (repo / path).relative_to(root).as_posix() for path in candidates ],
      },
      gate_dispatch.WireKey.SOURCE: gate_dispatch.build_embedded_entries([ checked ]),
      gate_dispatch.WireKey.RESULT: gate_dispatch.build_result_entries([ RequiresKey.RESULT ]),
      gate_dispatch.WireKey.DEDUP_KEY: f"{checked}{RequiresKey.DEDUP_SUFFIX}:{fingerprint}",
      gate_dispatch.WireKey.PROTOCOLS: gate_dispatch.build_embedded_protocols([ RequiresKey.PROTOCOL ]),
      gate_dispatch.WireKey.INHERIT_PROTOCOLS: False,
  }
  response = gate_dispatch.core_dispatch_job(root, bundle)
  job_id: str = response[gate_dispatch.WireKey.JOB_ID]

  # a dedup hit on a search that already finished is retired and the search queued afresh, once
  if response.get(gate_dispatch.WireKey.STATUS) == gate_dispatch.ALREADY_QUEUED_STATUS and \
      gate_tick.find_active_job_marker(root, RequiresKey.EXPERT, job_id) is not None:
    gate_dispatch.consume_stale_job(root, RequiresKey.EXPERT, job_id)
    job_id = gate_dispatch.core_dispatch_job(root, bundle)[gate_dispatch.WireKey.JOB_ID]
  return job_id
