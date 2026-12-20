"""
The `routing-fold` verb: the operator's ticked routing answers become lines of the routing-decision block.

A request's `# Routing` section carries the catalog coordinator's `[!question]` with an `attach` and a change-spawn
option for each existing asset the request touches. The option the operator ticks is the decision apply runs, but
apply reads only the `<!-- routing-decision ... -->` block. This verb moves every ticked routing line into that block,
drops the block lines the operator's choice overrides, and retires the answered question. Nothing is committed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Mapping


_BIN = Path(__file__).resolve().parent
if str(_BIN) not in sys.path:
  sys.path.insert(0, str(_BIN))

# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import note_ops  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
import spec_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


# The heading line that opens a request's routing section, matched whole.
_ROUTING_HEADING_RE = re.compile(r"^# Routing\s*$")
# Any H1 heading line, the one that ends the routing section.
_H1_RE = re.compile(r"^# \S")
# The opening and closing markers of the routing-decision block.
_BLOCK_OPEN = "<!-- routing-decision"
_BLOCK_CLOSE = "-->"
# The verbs a routing line opens with, each with the space that ends it.
_ROUTING_VERBS = ( "attach ", "spawn ", "reference ", "spawn-product " )
# The separator between an option's routing line and its consequence, when the line is not in backticks.
_CONSEQUENCE_SEP = " — "
# The backtick a routing line may be wrapped in.
_BACKTICK = "`"
# The owner-tag prefix of a section's first content line, which the section body handed to a writer leaves out.
_OWNER_TAG_PREFIX = "#expert/"


def _routing_line(option: str) -> str | None:
  """
  Read the routing line an option offers.

  Args:
    option: The option's text, past its checkbox.

  Returns:
    The routing line, or `None` when the option offers none.
  """
  text = option.strip().removeprefix(note_ops.RECOMMENDATION_MARK).strip()

  # a backticked span is the line itself; otherwise the line runs up to the consequence
  if text.startswith(_BACKTICK):
    line = text[1:].split(_BACKTICK, 1)[0]
  else:
    line = text.split(_CONSEQUENCE_SEP, 1)[0]
  line = " ".join(line.split())
  return line if line.startswith(_ROUTING_VERBS) else None


def _section_span(lines: list[str]) -> tuple[int, int] | None:
  """
  Locate the routing section among a text's lines.

  Args:
    lines: The text's lines.

  Returns:
    The index of the first line below the heading and the index of the line that ends the section, or `None` when the
    text has no routing section.
  """
  start = next(( index + 1 for index, line in enumerate(lines) if _ROUTING_HEADING_RE.match(line) ), None)

  # guard: no routing section at all
  if start is None:
    return None
  end = next(( index for index in range(start, len(lines)) if _H1_RE.match(lines[index]) ), len(lines))
  return start, end


def _question_end(lines: list[str], head: int) -> int:
  """
  Find where a callout that opens at `head` ends.

  Args:
    lines: The section's lines.
    head: The index of the callout's head line.

  Returns:
    The index of the first line past the callout.
  """
  end = head + 1
  while end < len(lines) and lines[end].startswith(">"):
    # guard: another callout's head ends this one
    if note_ops.ANY_CALLOUT_HEAD_RE.match(lines[end].strip()):
      break
    end += 1
  return end


def _answer(block_lines: list[str], roots: Mapping[str, str]) -> tuple[list[str], list[str]] | None:
  """
  Read the answer of one question, when it is a routing answer that can be folded.

  Args:
    block_lines: The callout's lines, its head included.
    roots: Product key to the product's repo-relative spec path.

  Returns:
    The ticked routing lines and the routing lines of every option, or `None` when the question is unsigned,
    unanswered, contradicted, or answered with something that is not a routing line.
  """
  quoted = [ line.strip() for line in block_lines[1:] if line.strip() != ">" ]

  # guard: only a question a coordinator signed is its answer to fold
  if not quoted or quoted[-1] not in note_ops.QUESTION_SIGNATURES:
    return None
  options = [ match for line in quoted if (match := note_ops.OPTION_LINE_RE.match(line)) ]
  # waiver: the named groups of `note_ops.OPTION_LINE_RE`, spelled once in the pattern beside it
  ticked = [ match["text"] for match in options if match["tick"].strip().lower() == note_ops.TICK ]
  ticked_lines = [ _routing_line(text) for text in ticked ]

  # guard: no tick, a tick that offers no routing line, or ticks that contradict make no answer to fold
  if not ticked or None in ticked_lines or note_ops.ticks_contradict(ticked, roots):
    return None
  # waiver: the named groups of `note_ops.OPTION_LINE_RE`, spelled once in the pattern beside it
  offered = [ line for match in options if (line := _routing_line(match["text"])) is not None ]
  return [ line for line in ticked_lines if line is not None ], offered


def _block_span(lines: list[str]) -> tuple[int, int] | None:
  """
  Locate the routing-decision block among the section's lines.

  Args:
    lines: The section's lines.

  Returns:
    The index of the block's opening line and the index past its closing line, or `None` when there is no block.
  """
  start = next(( index for index, line in enumerate(lines) if line.strip().startswith(_BLOCK_OPEN) ), None)

  # guard: the section holds no block
  if start is None:
    return None
  close = next(( index for index in range(start, len(lines)) if _BLOCK_CLOSE in lines[index] ), len(lines) - 1)
  return start, close + 1


def _merge(decisions: list[str], ticked: list[str], offered: list[str], roots: Mapping[str, str]) -> list[str]:
  """
  Merge one answer into the block's decision lines.

  Args:
    decisions: The block's current lines.
    ticked: The routing lines the operator ticked.
    offered: The routing lines of every option of the question.
    roots: Product key to the product's repo-relative spec path.

  Returns:
    The block's lines with every line the answer overrides dropped and the ticked lines appended in option order.
  """

  # Domain(spec.requests):
  # # The operator's tick overrides the routing block
  # The routing question offers the operator a choice for each existing asset the request touches, and the option
  # the operator ticks is the decision, whatever the block said before. A block line is dropped when it settles an
  # asset a ticked option settles, or when it repeats one of the question's options, ticked or not: a choice the
  # operator was offered and did not take is no decision. Lines about other targets stay where they were, and the
  # ticked lines follow them in the order the question offered them.

  # the assets the ticked lines settle, and the option lines the question offered, compared whole
  settled = { asset for line in ticked for asset in note_ops.routing_assets(line, roots) or () }
  overridden = { " ".join(line.split()) for line in ( *ticked, *offered ) }
  kept = [
      line for line in decisions
      if " ".join(line.split()) not in overridden
      and not settled.intersection(note_ops.routing_assets(line.strip(), roots) or ())
  ]
  return [ *kept, *ticked ]


def _fold_section(lines: list[str], roots: Mapping[str, str], *, closed: bool) -> tuple[list[str], int]:
  """
  Fold every answered routing question of the section into its block.

  Args:
    lines: The section's lines below its heading.
    roots: Product key to the product's repo-relative spec path.
    closed: Whether another section follows, so the section keeps a blank line before it.

  Returns:
    The section's new lines and the number of questions folded.
  """
  folded = 0
  decisions: list[str] = []
  index = 0
  while index < len(lines):
    # a line that opens no question is passed over
    if not note_ops.QUESTION_HEAD_RE.match(lines[index].strip()):
      index += 1
      continue
    end = _question_end(lines, index)

    # an unanswered, foreign or contradicted question stays where it is
    if (answer := _answer(lines[index:end], roots)) is None:
      index = end
      continue

    # the answered question leaves the section together with the blank line under it
    if end < len(lines) and not lines[end].strip():
      end += 1
    del lines[index:end]
    if folded == 0 and (span := _block_span(lines)) is not None:
      inner = "\n".join(lines[span[0]:span[1]]).replace(_BLOCK_OPEN, "", 1).rsplit(_BLOCK_CLOSE, 1)[0]
      decisions = [ line.strip() for line in inner.splitlines() if line.strip() ]
    decisions = _merge(decisions, *answer, roots)
    folded += 1

  # guard: nothing answered, so the section comes back as it was
  if not folded:
    return lines, 0

  # an existing block is rewritten where it stands; a new one closes the section
  block = [ _BLOCK_OPEN, *decisions, _BLOCK_CLOSE ]
  if (span := _block_span(lines)) is not None:
    lines[span[0]:span[1]] = block
    return lines, folded
  while lines and not lines[-1].strip():
    lines.pop()
  return [ *lines, "", *block, *([ "" ] if closed else []) ], folded


def fold_routing_answers(body: str, roots: Mapping[str, str] | None = None) -> tuple[str, int]:
  """
  Fold the operator's ticked routing answers into the routing-decision block of a request.

  Guarantees:
    - Only the `# Routing` section changes; every byte outside it stays identical.
    - A coordinator-signed question with at least one tick, every tick a routing line and no two ticks contradicting,
      is removed, and its ticked lines join the block; every other question is left as it is.
    - A block line that settles an asset a ticked line settles, or that repeats an option of the folded question,
      is dropped; the other block lines keep their order, and the block is created at the end of the section when
      none exists.
    - Folding the result again changes nothing.

  Args:
    body: The request's text.
    roots: Product key to the product's repo-relative spec path the change targets are resolved against; `None`
      resolves no product.

  Returns:
    The new text and the number of questions folded.
  """

  # Contract:
  # Only the `# Routing` section changes; every byte outside it stays identical. Only a coordinator-signed question
  # whose ticks are all routing lines and do not contradict is folded and removed; any other question stays byte for
  # byte. A block line settling an asset a ticked line settles, or repeating an option of the folded question, is
  # dropped, the rest keep their order, and the ticked lines follow in option order. A second call on the result
  # folds nothing and changes nothing.

  lines = body.split("\n")

  # guard: a request without a routing section has nothing to fold
  if (span := _section_span(lines)) is None:
    return body, 0
  start, end = span
  section, folded = _fold_section(lines[start:end], roots or {}, closed = end < len(lines))

  # guard: nothing folded leaves the text untouched
  if not folded:
    return body, 0
  return "\n".join([ *lines[:start], *section, *lines[end:] ]), folded


def routing_section_body(body: str) -> str:
  """
  Read the body of a request's routing section, the way a section writer returns it.

  Args:
    body: The request's text.

  Returns:
    The lines below the heading, without the owner tag and without surrounding blank lines; empty when the request
    has no routing section.
  """
  lines = body.split("\n")

  # guard: no section, no body
  if (span := _section_span(lines)) is None:
    return ""
  section = lines[span[0]:span[1]]

  # the owner tag is the dispatcher's to write, never part of the body
  first = next(( index for index, line in enumerate(section) if line.strip() ), None)
  if first is not None and section[first].startswith(_OWNER_TAG_PREFIX):
    del section[first]
  return "\n".join(section).strip("\n") + "\n"


def main(argv: list[str]) -> int:
  """
  Run `routing-fold` from the command line.

  Folds the ticked routing answers of a request. Without `--section-out` the request is rewritten in place when
  something was folded; with it the request stays untouched and the folded section body is written to the named
  file. Nothing is committed. Routing targets are resolved against the products registered in the request's vault.

  Notes:
    - Prints a JSON object with the number of questions folded to standard output.

  Args:
    argv: Command-line arguments, excluding the program name and subcommand.

  Returns:
    Exit code: 0 on success, including when nothing was folded; 2 when the request is missing.
  """
  # waiver: argparse CLI signature -- program name shown in --help / usage
  parser = argparse.ArgumentParser(prog = "lazycortex-specs routing-fold")
  # waiver: argparse CLI signature -- positional argument name
  parser.add_argument("note", type = Path)
  # waiver: argparse CLI signature -- option name
  parser.add_argument("--section-out", type = Path, default = None)
  args = parser.parse_args(argv)
  note: Path = args.note.resolve()

  # guard: the request must exist
  if not note.is_file():
    sys.stderr.write(f"no note: {note}\n")
    return 2

  # the products of the request's vault resolve the change targets
  vault = spec_paths.find_settings_root(note.parent)
  original = note.read_text(encoding = "utf-8")
  text, folded = fold_routing_answers(original, note_ops.product_roots(vault) if vault is not None else None)

  # the section goes to the writer's result, or the request is rewritten in place
  if args.section_out is not None:
    args.section_out.write_text(routing_section_body(text), encoding = "utf-8")
  elif folded:
    note.write_text(text, encoding = "utf-8")
  print(json.dumps({ "folded": folded }))
  return 0
