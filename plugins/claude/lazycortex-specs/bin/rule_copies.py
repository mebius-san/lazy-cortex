"""
Find the files of a plugin that retell a rule whose one source lists its characteristic lines.

A source is a reference whose `Characteristic lines` heading lists the exact phrases of its rule. Any other
markdown file of the plugin that holds two or more of one source's phrases retells that rule.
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


# The folders of a plugin whose markdown files are scanned, and the one that holds the sources.
_REFERENCES = "references"
_SCANNED_DIRS = ( _REFERENCES, "skills", "agents" )

# The suffix of a scanned file.
_MD_SUFFIX = ".md"

# A heading of level 2 to 4 naming the characteristic lines of the rule its file is the source of.
_LINES_HEADING = re.compile(r"^#{2,4}\s+.*Characteristic lines")

# Any heading, which ends the list under a characteristic-lines heading.
_ANY_HEADING = re.compile(r"^#{1,6}\s")

# A bullet whose characteristic line is the text inside its single backticks.
_LINE_BULLET = re.compile(r"^\s*-\s+`([^`]+)`")

# The fewest distinct lines of one source that make a file a copy of its rule.
_MIN_LINES = 2

# The keys of one finding and of the printed answer.
_SOURCE_KEY = "source"
_PATH_KEY = "path"
_LINES_KEY = "lines"
_COPIES_KEY = "copies"


def _read_lines(text: str) -> list[str]:
  """
  Read the characteristic lines a source lists.

  Args:
    text: The source file's text.

  Returns:
    The backticked text of every bullet under each characteristic-lines heading, up to the next heading, in file
    order and each once.
  """
  # a bullet counts only while a characteristic-lines heading is open; any later heading closes it
  lines: list[str] = []
  inside = False
  for raw in text.splitlines():
    if _ANY_HEADING.match(raw):
      inside = bool(_LINES_HEADING.match(raw))
      continue
    match = _LINE_BULLET.match(raw) if inside else None
    if match and match.group(1) not in lines:
      lines.append(match.group(1))
  return lines


def _find_all_markdown(root: Path) -> list[Path]:
  """
  List every markdown file a scan reads.

  Args:
    root: The plugin root.

  Returns:
    Every `.md` file under the scanned folders of `root`, recursively, sorted.
  """
  # each scanned folder is walked whole; a folder the plugin does not have adds nothing
  found: list[Path] = []
  for folder in _SCANNED_DIRS:
    for current, _dirs, files in os.walk(root / folder):
      found.extend(Path(current) / name for name in files if name.endswith(_MD_SUFFIX))
  return sorted(found)


def find_rule_copies(root: Path) -> list[dict]:
  """
  Find every file of a plugin that retells a rule another file is the source of.

  Guarantees:
    - The findings are sorted by source, then by path.
    - A source is never reported as a copy of itself.
    - A file is reported for a source only when it holds two or more distinct lines of that source.

  Notes:
    - Reads every markdown file under the scanned folders of `root`; nothing is written.

  Args:
    root: The plugin root holding `references/`, `skills/` and `agents/`.

  Returns:
    One `{"source", "path", "lines"}` finding per source and file that holds two or more distinct lines of that
    source, with paths relative to `root` in POSIX form and the matched lines sorted. Empty when no file retells
    a rule or no source exists.
  """

  # Domain(spec.prose):
  # # A rule is told in one place
  # A rule the plugin states in prose has one source: the reference that lists the rule's characteristic lines,
  # the exact phrases a retelling cannot avoid. Any other file of the plugin that holds two or more of one rule's
  # phrases retells that rule instead of pointing at its source. A single phrase is a mention in place, not a
  # retelling. A source never counts as a copy of itself, and a file that retells two rules is reported once for
  # each.

  # Contract:
  # The findings are sorted by source, then by path, so callers read them in a fixed order.
  # A source is never reported as a copy of itself.
  # A file is reported for a source only when it holds two or more distinct lines of that source.

  # the sources are the references that list characteristic lines
  files = _find_all_markdown(root)
  sources = { path: lines for path in files if path.parent == root / _REFERENCES
              and (lines := _read_lines(path.read_text(encoding = "utf-8"))) }

  # every other file is matched against every source's lines
  copies: list[dict] = []
  for source, lines in sources.items():
    for path in files:
      # guard: a source is never a copy of its own rule
      if path == source:
        continue
      text = path.read_text(encoding = "utf-8")
      matched = sorted(line for line in lines if line in text)
      if len(matched) >= _MIN_LINES:
        copies.append({ _SOURCE_KEY: source.relative_to(root).as_posix(),
                        _PATH_KEY: path.relative_to(root).as_posix(), _LINES_KEY: matched })

  # the findings in a stable order
  return sorted(copies, key = lambda copy: ( copy[_SOURCE_KEY], copy[_PATH_KEY] ))


def main(argv: list[str]) -> int:
  """
  Run the `rule-copies` verb and print its findings as one JSON object.

  Notes:
    - Writes the JSON object to standard output.

  Args:
    argv: Command-line arguments, excluding the program name.

  Returns:
    0 always; the findings are printed as `{"copies": [...]}`.
  """
  # the plugin this module ships in is the default root
  parser = argparse.ArgumentParser(prog = "lazycortex-specs rule-copies")
  # waiver: argparse CLI signature -- option flag and its help text
  parser.add_argument("--root", type = Path, default = Path(__file__).resolve().parent.parent,
                      help = "plugin root holding references/, skills/ and agents/")
  args = parser.parse_args(argv)

  # the findings are the whole answer
  print(json.dumps({ _COPIES_KEY: find_rule_copies(args.root) }))
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
