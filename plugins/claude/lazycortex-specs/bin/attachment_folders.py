"""
Where a spec document's attachments sit, and the links that point at them.

A markdown attachment is a spec document and sits beside its owner. Every other attachment sits in a folder named
after its owner document, inside the owner's own folder, and a test report's attachments go one level deeper, into the
folder of the build whose entry links them.
"""
from __future__ import annotations

from typing import Callable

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
import spec_frontmatter  # noqa: E402  # pylint: disable=import-error,wrong-import-position
# waiver: deferred sibling import follows the sys.path.insert above (ruff E402 by design); resolved at runtime via
# sys.path
# pylint: disable-next=import-error,wrong-import-position
from spec_keys import SiblingDoc  # noqa: E402


# A replacement callback: a link target and the build of the line it sits on in, the new target or None out.
LinkReplacer = Callable[[ str, int | None ], str | None]

# The suffix of a markdown attachment, which stays beside its owner, matched case-insensitively.
_MD_SUFFIX = ".md"

# The folder of one build's attachments inside a test report's attachment folder.
_BUILD_FOLDER = "build-{build}"

# The capture groups of the patterns below: a heading's build number, a link's opening delimiter, the
# angle bracket that may follow it, and the link's target.
_GROUP_BUILD = "build"
_GROUP_OPEN = "open"
_GROUP_ANGLE = "angle"
_GROUP_TARGET = "target"

# The heading of one build's entry in a report journal.
_ENTRY_RE = re.compile(r"^#### build[ \t]+(?P<build>\d+)[ \t]*\r?\n?$")

# A link target in one of the four shapes a writer spells it in: an inline link `[a](x)`, a titled inline
# link `[a](x "t")`, a reference definition `[a]: x`, and an HTML source attribute `src="x"`. Only the
# opening delimiter is captured and replayed, so whatever closes each shape stays as written. A target in angle
# brackets runs to the closing one, blanks included. Any other may hold balanced parentheses, two deep, as long as
# the link closes right after it; a target whose parentheses do not balance ends at the first closing one.
_BALANCED = r"""(?:[^()"'\s]|\((?:[^()"'\s]|\([^()"'\s]*\))*\))+"""
_LINK_RE = re.compile(
    r"""(?P<open>(?P<inline>\]\()|\]:[ \t]*|src[ \t]*=[ \t]*["'])(?P<angle><)?"""
    r"""(?P<target>(?(angle)[^<>\r\n]+(?=>)|(?:"""
    + _BALANCED + r"""(?(inline)(?=\)|[ \t]+["'(])|(?=["'\s]|$))|[^)"'\s]+)))""")

# An inline code span: a backtick run, the shortest text, and a closing run of the same length.
_CODE_SPAN_RE = re.compile(r"(`+).+?(?<!`)\1(?!`)")


def is_foldable(name: str) -> bool:
  """
  Tell whether an attachment of this name sits in its owner's attachment folder rather than beside the owner.

  Args:
    name: The attachment's filename.

  Returns:
    True for every file that is not markdown; False for a markdown attachment.
  """

  # Domain(spec.lifecycle):
  # # Only a document sits beside the documents
  # An asset folder shows the operator the asset's documents. A markdown attachment is a document of its own,
  # reviewed and staged with its owner, so it sits beside its owner. Every other attachment, a picture, a mockup or
  # a data file, is material of the document that returned it and sits in that document's own attachment folder.

  return not name.lower().endswith(_MD_SUFFIX)


def folder_of(owner: str, build: int | None = None) -> str:
  """
  Name the folder an owner document's non-markdown attachments sit in.

  Args:
    owner: The owner document's filename.
    build: The build whose entry links the attachment; only a test report reads it.

  Returns:
    The folder relative to the owner's own folder, with forward slashes.
  """

  # Domain(spec.lifecycle):
  # # A test run's pictures stay with the build they show
  # A document's attachments sit in a folder named after the document. A test report records every build, so
  # its attachments are split once more, by the build whose entry links them: a later build's snapshot never
  # replaces an earlier build's one of the same name, and every entry keeps showing the pictures of its own run.
  # An attachment of a test report that no build entry claims sits directly in the report's folder.

  folder = Path(owner).stem

  # guard: only a test report splits its attachments by build, and only when the build is known
  if Path(owner).name != SiblingDoc.TEST_REPORT or build is None:
    return folder
  return f"{folder}/{_BUILD_FOLDER.format(build = build)}"


def entry_builds(lines: list[str]) -> list[int | None]:
  """
  Name the build entry each line of a report journal sits in.

  Args:
    lines: The document's lines, with or without their line endings.

  Returns:
    One value per line: the build of the `#### build <k>` heading above it, the heading itself included, or None
    before the first heading. A heading inside a fenced block opens no entry.
  """
  fenced = spec_frontmatter.fenced_lines(lines)
  builds: list[int | None] = []
  current: int | None = None
  for index, line in enumerate(lines):
    heading = None if fenced[index] else _ENTRY_RE.match(line)
    if heading is not None:
      current = int(heading.group(_GROUP_BUILD))
    builds.append(current)
  return builds


def rewrite_links(lines: list[str], replace: LinkReplacer) -> list[str]:
  """
  Rewrite the link targets of a markdown document through a callback.

  Covers an inline link, a titled inline link, a reference definition, and an HTML `src` attribute. A target may hold
  balanced parentheses, and one in angle brackets is offered, and replaced, without them. A target inside a
  fenced block or an inline code span is an example and is never offered to the callback.

  Args:
    lines: The document's lines, with or without their line endings.
    replace: Called with each link target and the build entry its line sits in, in document order; returns the new
      target, or None to keep it.

  Returns:
    The lines with every replaced target rewritten and every other byte as it was.
  """
  fenced = spec_frontmatter.fenced_lines(lines)
  builds = entry_builds(lines)
  out: list[str] = []
  for index, line in enumerate(lines):
    # guard: a fenced line is code, never a link
    if fenced[index]:
      out.append(line)
      continue

    # one target, replaced when the callback names a new one
    def _swap(match: re.Match, build: int | None = builds[index]) -> str:
      new = replace(match.group(_GROUP_TARGET), build)
      return match.group(0) if new is None else f"{match.group(_GROUP_OPEN)}{match.group(_GROUP_ANGLE) or ''}{new}"

    # the prose pieces between code spans are rewritten, the spans themselves kept as written
    prose = [ _LINK_RE.sub(_swap, part) for part in _CODE_SPAN_RE.split(line)[::2] ]
    spans = [ span.group(0) for span in _CODE_SPAN_RE.finditer(line) ]
    out.append("".join(piece for pair in zip(prose, [ *spans, "" ], strict = True) for piece in pair))
  return out


def find_links(lines: list[str]) -> list[tuple[str, int | None]]:
  """
  List the link targets of a markdown document with the build entry each sits in.

  Args:
    lines: The document's lines, with or without their line endings.

  Returns:
    Each target and its line's build entry, in document order, by the shapes and exclusions `rewrite_links` uses.
  """
  found: list[tuple[str, int | None]] = []

  # collect every target the rewrite would offer, keeping each as it is
  def _collect(target: str, build: int | None) -> None:
    found.append(( target, build ))

  # the rewrite walks the document and changes nothing, since the callback never names a new target
  rewrite_links(lines, _collect)
  return found
