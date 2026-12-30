"""
The release plan of a product: which asset the operator wants in which release.

The operator writes the plan as plain text in `releases/plan.md`. The product coordinator translates that text into
conditions once per edit, and every later question — which release an asset belongs to — is answered from the
conditions by code. The conditions, the digest of the text they were translated from and the operator's answers about
assets the text does not name are kept in the tracked state corner.
"""
from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass, field
from operator import attrgetter
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Collection


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import asset_shelves  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import resolve_product  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import ReleaseKey, ReleasePlanKey  # noqa: E402


_ENCODING = "utf-8"
_NEWLINE = "\n"
_TOKEN_SEP = "/"
_SPEC_PATH_KEY = "spec_path"

# The keys of a rule that say which assets it takes, and every key a rule may carry
_CONDITION_KEYS = frozenset({
    ReleasePlanKey.RULE_ASSET, ReleasePlanKey.RULE_TYPE, ReleasePlanKey.RULE_UNDER, ReleasePlanKey.RULE_ALL,
})
_RULE_KEYS = _CONDITION_KEYS | { ReleasePlanKey.RULE_EXCEPT }


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class PlannedRelease:
  """
  One release the plan describes.

  Attributes:
    release: The release's number.
    lines: The numbers of the plan's lines that describe the release.
    rules: The conditions that put an asset into the release.
  """

  release: int
  lines: tuple[int, ...]
  rules: tuple[dict, ...]


# ----------------------------------------------------------------------------------------
@dataclass(frozen = True)
class ReleasePlan:
  """
  The release plan of one product as it stands on disk.

  Guarantees:
    - An asset is the same one on a shelf of finished assets and off it: its token finds the same rules and the same
      answer however it spells the shelf folders.

  Attributes:
    path: The plan's file.
    lines: The non-empty lines of the plan's text, in order; the first one is line 1.
    translated: Whether the stored conditions were translated from the text as it stands now.
    releases: The releases the conditions describe, in the plan's order.
    answers: The operator's answers about single assets: the asset's token mapped to a release number, or to None
      for an asset the operator leaves outside the plan.
  """

  # Contract:
  # An asset is the same one on a shelf of finished assets and off it: its token MUST find the same rules and the
  # same answer of the operator however it spells the shelf folders.

  path: Path
  lines: tuple[str, ...]
  translated: bool
  releases: tuple[PlannedRelease, ...] = ()
  answers: dict[str, int | None] = field(default_factory = dict)

  @property
  def digest(self) -> str:
    """
    The digest of the plan's text as it stands now, blank lines and the blanks around a line ignored.
    """
    return _compute_digest(self.lines)

  def has_section(self, release: int) -> bool:
    """
    Tell whether the plan describes a release.

    Args:
      release: The release's number.

    Returns:
      True when the conditions carry a section for the release.
    """
    return any(planned.release == release for planned in self.releases)

  def is_answered(self, token: str, current: int) -> bool:
    """
    Tell whether an answer of the operator about where an asset goes still holds.

    Args:
      token: The asset folder's path relative to the release owner's root.
      current: The number of the release that is open, or that starts next.

    Returns:
      True for an answer naming the current release or a later one, and for the answer to leave the asset outside the
      plan; False without an answer and for one naming a release already past.
    """
    answer = self.answers.get(asset_shelves.bare_token(token), 0)
    return answer is None or answer >= current

  def find_release(self, token: str, types: Collection[str], current: int) -> int | None:
    """
    Name the release an asset belongs to.

    Args:
      token: The asset folder's path relative to the release owner's root.
      types: The asset's type and the type it is an alias of.
      current: The number of the release that is open, or that starts next.

    Returns:
      The release's number; None for an asset the operator leaves outside the plan, and for one no section takes
      while the current release has a section of its own.
    """

    # Domain(spec.lifecycle):
    # # Which release a planned asset belongs to
    # The operator describes the coming releases of a product in plain text, one passage per release. A passage may
    # name an asset or describe a kind of assets, such as all bugs. An asset named outright goes to the release that
    # names it, even when another release takes its whole kind. Next comes the operator's own answer about the asset,
    # and last the descriptions of kinds. When two passages claim the asset with equal strength, the one standing
    # higher in the plan takes it. A passage about a release that is already past counts for nothing.
    # A current release the plan does not describe takes everything the plan gave to no other release, exactly as a
    # product without a plan does. Once the current release is described, an asset no passage takes waits outside
    # every release until the operator says where it goes.

    # a section below the current release describes one that is already past
    ahead = [ planned for planned in self.releases if planned.release >= current ]

    # an asset named outright goes where it is named, whatever else would take it
    for planned in ahead:
      if any(ReleasePlanKey.RULE_ASSET in rule and _is_rule_met(rule, token, types) for rule in planned.rules):
        return planned.release

    # the operator's answer about this one asset comes before any description of a kind
    if self.is_answered(token, current):
      return self.answers[asset_shelves.bare_token(token)]

    # the descriptions of kinds, the section standing higher in the plan first
    for planned in ahead:
      if any(_is_rule_met(rule, token, types) for rule in planned.rules):
        return planned.release

    # a current release without a section takes whatever is left
    return None if self.has_section(current) else current


def _is_rule_met(rule: dict, token: str, types: Collection[str]) -> bool:
  """
  Tell whether an asset meets every condition of a rule.

  Args:
    rule: The rule, already validated.
    token: The asset folder's path relative to the release owner's root.
    types: The asset's type and the type it is an alias of.

  Returns:
    True when all conditions the rule names hold and the asset is not among its exceptions.
  """
  # an asset is the same one on a shelf and off it, whichever way the caller or the rule spells it
  token = asset_shelves.bare_token(token)

  # guard: an asset the rule excepts is never taken by it
  if token in map(asset_shelves.bare_token, rule.get(ReleasePlanKey.RULE_EXCEPT, [])):
    return False

  # every condition the rule names must hold; `all` holds for any asset
  if ReleasePlanKey.RULE_ASSET in rule and asset_shelves.bare_token(rule[ReleasePlanKey.RULE_ASSET]) != token:
    return False
  if ReleasePlanKey.RULE_TYPE in rule and rule[ReleasePlanKey.RULE_TYPE] not in types:
    return False
  under = rule.get(ReleasePlanKey.RULE_UNDER)
  return under is None or \
      token.startswith(f"{asset_shelves.bare_token(under.rstrip(_TOKEN_SEP))}{_TOKEN_SEP}")


def plan_path(owner_root: Path) -> Path:
  """
  Name the plan file of a product that owns releases.

  Args:
    owner_root: The product's root folder.

  Returns:
    The path of `releases/plan.md`, whether or not it exists.
  """
  return owner_root / ReleaseKey.FOLDER / ReleasePlanKey.FILE


def is_plan_file(path: Path) -> bool:
  """
  Tell whether a path is where a product keeps its release plan.

  Args:
    path: The path, existing or not.

  Returns:
    True for `plan.md` directly in a releases folder.
  """
  return path.name == ReleasePlanKey.FILE and path.parent.name == ReleaseKey.FOLDER


def find_all_plan_files(repo: Path, products: dict) -> dict[str, Path]:
  """
  Collect the existing plan files of the products that own releases.

  Args:
    repo: The settings root.
    products: The products registry.

  Returns:
    The plan file paths by release owner's product key, in key order; a product without a plan file is absent.

  Raises:
    spec_paths.VaultRootError: When the catalog's content root cannot be resolved from the settings.
  """
  content_root = spec_paths.spec_content_root(repo)

  # only a product that owns its releases plans them; the file of any other product is no plan, and an owner whose
  # record gives no usable path has no folder to keep one in
  files = { key: plan_path(content_root / spec_path) for key in sorted(products)
            if resolve_product.find_release_owner_key(repo, key, products = products) == key
            and isinstance(spec_path := products[key].get(_SPEC_PATH_KEY), str) and spec_path }
  return { key: path for key, path in files.items() if path.is_file() }


def state_path(repo: Path, owner_key: str) -> Path:
  """
  Name the file the conditions of a product's plan are kept in.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.

  Returns:
    The path in the tracked state corner, whether or not it exists.
  """
  return spec_paths.state_file(repo, ReleasePlanKey.STATE_TEMPLATE.format(product = owner_key))


def _split_text(path: Path) -> tuple[str, str]:
  """
  Split a plan file into its frontmatter and its text.

  Args:
    path: The existing plan file.

  Returns:
    The frontmatter block, empty when there is none, and the text after it.
  """
  text = spec_paths.read_text(path)
  _values, end = spec_frontmatter.parse(text)
  return text[:end], text[end:]


def _find_text_lines(body: str) -> tuple[str, ...]:
  """
  List the non-empty lines of a plan's text.

  Args:
    body: The plan's text without its frontmatter.

  Returns:
    The lines in order, each without the blanks around it.
  """
  return tuple(line.strip() for line in body.split(_NEWLINE) if line.strip())


def _compute_digest(lines: Collection[str]) -> str:
  """
  Name a plan's text by a digest that ignores blank lines and the blanks around a line.

  Args:
    lines: The non-empty lines of the text.

  Returns:
    The SHA-256 hex digest.
  """
  return hashlib.sha256(_NEWLINE.join(lines).encode(_ENCODING)).hexdigest()


def _read_state(repo: Path, owner_key: str) -> dict:
  """
  Read the stored conditions of a product's plan.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.

  Returns:
    The stored object; empty when nothing was stored yet.

  Raises:
    ValueError: If the stored file is not a JSON object.
  """
  path = state_path(repo, owner_key)

  # guard: a plan never translated has no stored conditions
  if not path.is_file():
    return {}

  # a broken file is an error, never an empty plan: an empty plan would let every asset into the current release
  state = json.loads(path.read_text(encoding = _ENCODING))

  # guard: anything but an object holds no conditions
  if not isinstance(state, dict):
    raise ValueError(f"{path.name}: not a JSON object")
  return state


def _write_state(repo: Path, owner_key: str, *,
                 digest: str,
                 releases: Collection[PlannedRelease],
                 answers: dict[str, int | None]) -> None:
  """
  Store the conditions of a product's plan.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    digest: The digest of the text the conditions were translated from; empty when they were translated from none.
    releases: The described releases, in the plan's order.
    answers: The operator's answers about single assets.
  """
  path = state_path(repo, owner_key)
  path.parent.mkdir(parents = True, exist_ok = True)
  spec_paths.write_text_atomic(path, json.dumps({
      ReleasePlanKey.PRODUCT: owner_key,
      ReleasePlanKey.DIGEST: digest,
      ReleasePlanKey.RELEASES: [
          { ReleasePlanKey.RELEASE: planned.release, ReleasePlanKey.LINES: list(planned.lines),
            ReleasePlanKey.RULES: list(planned.rules) }
          for planned in releases
      ],
      ReleasePlanKey.ANSWERS: dict(sorted(answers.items())),
  }, ensure_ascii = False, indent = 2) + _NEWLINE)


def read_plan(repo: Path, owner_key: str, owner_root: Path) -> ReleasePlan | None:
  """
  Read the release plan of a product.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.

  Returns:
    The plan, with the stored conditions; None when the product has no plan file or the file holds no text.

  Raises:
    ValueError: If the stored conditions cannot be read.
  """
  path = plan_path(owner_root)

  # guard: no plan file, no plan
  if not path.is_file():
    return None
  lines = _find_text_lines(_split_text(path)[1])

  # guard: a plan nobody has written anything into plans nothing
  if not lines:
    return None

  # the conditions count only while the text they were translated from is still the plan's text
  state = _read_state(repo, owner_key)
  return ReleasePlan(
      path = path, lines = lines, translated = state.get(ReleasePlanKey.DIGEST) == _compute_digest(lines),
      releases = tuple(
          PlannedRelease(entry[ReleasePlanKey.RELEASE], tuple(entry[ReleasePlanKey.LINES]),
                         tuple(entry[ReleasePlanKey.RULES]))
          for entry in state.get(ReleasePlanKey.RELEASES, [])
      ),
      answers = dict(state.get(ReleasePlanKey.ANSWERS, {})),
  )


def _require_plan(repo: Path, owner_key: str, owner_root: Path) -> ReleasePlan:
  """
  Read the release plan of a product that must have one.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.

  Returns:
    The plan.

  Raises:
    ValueError: If the product has no plan, or its stored conditions cannot be read.
  """
  plan = read_plan(repo, owner_key, owner_root)

  # guard: without a plan there is nothing to answer for
  if plan is None:
    raise ValueError(f"no release plan: {plan_path(owner_root).as_posix()}")
  return plan


# waiver: the value arrives as decoded JSON of any shape; this check is what narrows it
def _is_number(value: object) -> bool:
  """
  Tell whether a decoded JSON value is a positive whole number.

  Args:
    value: The decoded value.

  Returns:
    True for an integer above zero; a boolean is no number.
  """
  return isinstance(value, int) and not isinstance(value, bool) and value > 0


# waiver: the rule arrives as decoded JSON of any shape; this check is what narrows it
def _find_rule_problem(rule: object) -> str | None:
  """
  Name what is wrong with a rule.

  Args:
    rule: The decoded rule.

  Returns:
    The problem; None for a well-formed rule.
  """
  # guard: a rule is an object with known keys only
  if not isinstance(rule, dict) or not rule.keys() <= _RULE_KEYS:
    return f"unknown rule: {rule!r}"

  # guard: a rule that names no condition would take every asset by accident
  if not rule.keys() & _CONDITION_KEYS:
    return f"rule names no condition: {rule!r}"

  # each key holds a value of its own kind
  for key in ( ReleasePlanKey.RULE_ASSET, ReleasePlanKey.RULE_TYPE, ReleasePlanKey.RULE_UNDER ):
    if key in rule and not (isinstance(rule[key], str) and rule[key].strip(_TOKEN_SEP)):
      return f"{key} must be a non-empty string: {rule!r}"
  if rule.get(ReleasePlanKey.RULE_ALL, True) is not True:
    return f"{ReleasePlanKey.RULE_ALL} must be true: {rule!r}"
  excepted = rule.get(ReleasePlanKey.RULE_EXCEPT, [])
  if not isinstance(excepted, list) or not all(isinstance(token, str) for token in excepted):
    return f"{ReleasePlanKey.RULE_EXCEPT} must list asset tokens: {rule!r}"
  return None


# waiver: the conditions arrive as decoded JSON of any shape; this parser is what narrows them
def _parse_conditions(conditions: object, line_count: int) -> list[PlannedRelease]:
  """
  Validate the conditions translated from a plan and put them in the order of its text.

  Args:
    conditions: The decoded conditions, one object per described release.
    line_count: How many non-empty lines the plan has.

  Returns:
    The described releases, in the order their sections stand in the text.

  Raises:
    ValueError: If the conditions are malformed, name a release twice, or name one line twice for a release.
  """
  # guard: the conditions are a list of releases
  if not isinstance(conditions, list):
    raise ValueError("conditions must be a list of releases")
  parsed: list[PlannedRelease] = []
  for entry in conditions:
    # guard: every entry carries exactly the three known keys
    if not isinstance(entry, dict) or \
        entry.keys() != { ReleasePlanKey.RELEASE, ReleasePlanKey.LINES, ReleasePlanKey.RULES }:
      raise ValueError(f"unknown release entry: {entry!r}")
    release, lines, rules = ( entry[ReleasePlanKey.RELEASE], entry[ReleasePlanKey.LINES],
                              entry[ReleasePlanKey.RULES] )

    # guard: a release is named by its number, once
    if not _is_number(release) or any(planned.release == release for planned in parsed):
      raise ValueError(f"release must be a number named once: {release!r}")

    # guard: a section is made of lines the plan has; one line may describe several releases
    if not isinstance(lines, list) or not lines or \
        not all(_is_number(line) and line <= line_count for line in lines) or \
        len(set(lines)) != len(lines):
      raise ValueError(f"release {release}: lines must be the plan's own lines, each named once: {lines!r}")

    # guard: every rule is well-formed
    if not isinstance(rules, list) or (problem := next(filter(None, map(_find_rule_problem, rules)), None)):
      raise ValueError(f"release {release}: {problem if isinstance(rules, list) else 'rules must be a list'}")
    parsed.append(PlannedRelease(release, tuple(sorted(lines)), tuple(rules)))

  # the plan's order is the order of the text, whatever order the conditions came in
  return sorted(parsed, key = attrgetter(ReleasePlanKey.LINES))


# waiver: the conditions arrive as decoded JSON of any shape; the parser below narrows them before any use
def write_conditions(repo: Path, owner_key: str, owner_root: Path, conditions: object) -> None:
  """
  Store the conditions translated from a product's plan as it stands now.

  Guarantees:
    - Malformed conditions are refused as a whole and nothing is written.
    - The operator's stored answers survive every new translation.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.
    conditions: One `{"release", "lines", "rules"}` object per described release.

  Raises:
    ValueError: If the product has no plan, its stored conditions cannot be read, or the new conditions are
      malformed; nothing is written then.
    OSError: If a file cannot be read or written.
  """

  # Contract:
  # Malformed conditions are refused as a whole with `ValueError` and nothing is written, and the operator's stored
  # answers survive every new translation.

  plan = _require_plan(repo, owner_key, owner_root)
  _write_state(repo, owner_key, digest = _compute_digest(plan.lines),
               releases = _parse_conditions(conditions, len(plan.lines)), answers = plan.answers)


def assign(repo: Path, owner_key: str, owner_root: Path, token: str, release: int | None) -> None:
  """
  Store the operator's answer about where one asset goes.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.
    token: The asset folder's path relative to the release owner's root.
    release: The number of the release that takes the asset; None to leave it outside the plan.

  Raises:
    ValueError: If the product has no plan, its stored conditions cannot be read, or the release is no positive
      number; nothing is written then.
    OSError: If a file cannot be read or written.
  """
  plan = _require_plan(repo, owner_key, owner_root)

  # guard: an answer names a release by its number, or leaves the asset out
  if release is not None and not _is_number(release):
    raise ValueError(f"release must be a number: {release!r}")
  _write_state(repo, owner_key, digest = _read_state(repo, owner_key).get(ReleasePlanKey.DIGEST, ""),
               releases = plan.releases, answers = { **plan.answers, asset_shelves.bare_token(token): release })


def keep_translated(repo: Path, owner_key: str, owner_root: Path) -> Path:
  """
  Take the plan's text as it stands now for the one its stored conditions were translated from.

  Meant for a change that rewrote links in the plan and left its meaning alone.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.

  Returns:
    The file of the stored conditions, rewritten.

  Raises:
    ValueError: If the product has no plan, or its stored conditions cannot be read.
    OSError: If a file cannot be read or written.
  """
  plan = _require_plan(repo, owner_key, owner_root)
  _write_state(repo, owner_key, digest = plan.digest, releases = plan.releases, answers = plan.answers)
  return state_path(repo, owner_key)


def drop_release(repo: Path, owner_key: str, owner_root: Path, release: int) -> list[Path]:
  """
  Take the section of a closed release out of a product's plan.

  The operator's answers that put an asset into that release are forgotten with it.

  Guarantees:
    - Only the lines that describe the closed release and no other one leave the plan; every other line stays byte
      for byte.
    - The blank lines around the removed section close into one; a section at the top or the end of the text leaves
      the blank lines outside it as they were and takes those between it and the rest of the text along.
    - The plan stays translated.

  Args:
    repo: The settings root.
    owner_key: The release owner's product key.
    owner_root: The product's root folder.
    release: The closed release's number.

  Returns:
    The files written: the plan and its stored conditions; empty when there is no plan, the plan is not translated,
    or it has no section for the release.

  Raises:
    ValueError: If the stored conditions cannot be read.
    OSError: If a file cannot be read or written.
  """

  # Contract:
  # Only the lines that describe the closed release and no other one leave the plan, and every other line stays
  # byte for byte. The blank lines around the removed section close into one; a section at the top or the end of the
  # text leaves the blank lines outside it as they were and takes those between it and the rest of the text along.
  # The plan stays translated.

  # Domain(spec.lifecycle):
  # # A closed release leaves the plan
  # Once a release is closed, its passage is taken out of the operator's plan and nothing else in the text is
  # touched, a line that also describes another release included: the plan looks only ahead, and the history of
  # releases is kept in their archive. A plan the operator has changed since it was last read is left alone, because
  # nobody can say yet which of its lines still describe the closed release; the next reading of the plan settles
  # that.

  plan = read_plan(repo, owner_key, owner_root)

  # guard: only a translated plan knows which lines describe the release
  if plan is None or not plan.translated or not plan.has_section(release):
    return []
  gone = { line for planned in plan.releases if planned.release == release for line in planned.lines } - \
      { line for planned in plan.releases if planned.release != release for line in planned.lines }

  # the remaining text; the blank lines met since the last kept line are settled once the next kept line is known
  head, body = _split_text(plan.path)
  kept: list[str] = []
  blanks: list[str] = []
  number = 0
  gap_at: int | None = None
  for line in body.split(_NEWLINE):
    # a blank line belongs to the seam or to the text only once the line after it is known
    if not line.strip():
      blanks.append(line)
      continue
    number += 1

    # a line of the closed release's section leaves, and the blank lines before it are remembered as the seam's
    if number in gone:
      gap_at = len(blanks) if gap_at is None else gap_at
      del blanks[gap_at:]
      continue

    # across a seam the blank lines close into one, at the top of the text those above the section stay
    if gap_at is not None:
      blanks = blanks[:1] if kept else blanks[:gap_at]
    kept += [ *blanks, line ]
    blanks, gap_at = [], None

  # below the last kept line only the blank lines after the section stay, or all of them without a section there
  text = _NEWLINE.join([ *kept, *(blanks if gap_at is None else blanks[gap_at:]) ])
  spec_paths.write_text_atomic(plan.path, head + text)

  # the other sections keep their lines under the numbers those lines have now
  releases = [
      PlannedRelease(planned.release, tuple(line - sum(1 for lost in gone if lost < line) for line in planned.lines),
                     planned.rules)
      for planned in plan.releases if planned.release != release
  ]
  _write_state(repo, owner_key, digest = _compute_digest(_find_text_lines(text)), releases = releases,
               answers = { token: answer for token, answer in plan.answers.items() if answer != release })
  return [ plan.path, state_path(repo, owner_key) ]
