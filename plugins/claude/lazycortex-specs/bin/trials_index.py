"""
Logic behind the `lazycortex-specs trials-index <dir> [--standing <plan>] [--plan <plan>]` verb.

The verb reads the header every file of a product's scenarios folder carries and prints one table of the folder's
scenarios, then the files without a valid header and, against the plans it is given, the parts and test cases that
do not match.
"""
from __future__ import annotations

from typing import NamedTuple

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
import doc_paths  # noqa: E402  # pylint: disable=import-error,wrong-import-position


_ENCODING = "utf-8"
# A byte the encoding cannot read becomes a replacement mark, so a binary file reads as a file without a header
_DECODE_ERRORS = "replace"
_EXIT_OK = 0
_EXIT_USAGE = 2

# The line-comment markers a header may use; the first one a line starts with is that line's marker
_MARKERS = ( "//", "--", "#", ";" )
_SHEBANG = "#!"
_CODING_RE = re.compile(r"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+")
_FIELD_RE = re.compile(r"^([a-z]+):[ \t]*(.*)$")
_JSON_SUFFIX = ".json"
_PYC_SUFFIX = ".pyc"
_PYCACHE = "__pycache__"
_HIDDEN = "."

# Header keys
_TRIAL = "trial"
_ROLE = "role"
_PART = "part"
_RUN = "run"
_CASE = "case"
_LINE_KEYS = frozenset(( _TRIAL, _PART, _RUN, _CASE ))
_JSON_KEYS = frozenset(( _ROLE, _PART, _RUN, _CASE ))

# Roles
_SCENARIO = "scenario"
_HARNESS = "harness"
_LAUNCH = "launch"
_BROWSER = "browser"
_SUPPORT = "support"
_ROLES = ( _SCENARIO, _HARNESS, _LAUNCH, _BROWSER, _SUPPORT )
_PART_ROLES = frozenset(( _SCENARIO, ))
_RUN_ROLES = frozenset(( _SCENARIO, _LAUNCH, _BROWSER ))
_CASE_ROLES = frozenset(( _SCENARIO, _BROWSER ))

# Plan reading
_SMOKE_PART = "smoke"
_REGRESSION = "Regression"
_TESTS = "Tests"
_H1 = "# "
_H2 = "## "
_H3 = "### "
_BULLET = "- "
_TYPE_BULLET = "- **Type**"

# Output
_NONE_LINE = "- none"
_PIPE = "|"
_PIPE_ESCAPED = "\\|"
_CASE_JOIN = "; "

# The command line
_PROG = "lazycortex-specs trials-index"
_ARG_DIR = "dir"
_OPT_STANDING = "--standing"
_OPT_PLAN = "--plan"


class TrialHeader(NamedTuple):
  """
  The header of one file of a scenarios folder.

  Attributes:
    role: Role the file plays in the folder.
    part: Product part a scenario belongs to, empty for a role that carries none.
    run: Run the file belongs to, empty for a role that carries none.
    cases: Test cases the file covers, empty for a role that carries none.
  """

  role: str
  part: str = ""
  run: str = ""
  cases: tuple[ str, ... ] = ()


class HeaderError(ValueError):
  """
  A header is missing or breaks a rule of the header format.
  """


class HeaderReader:
  """
  Reads the header of one scenarios-folder file from its text.
  """

  def read(self, path: Path) -> TrialHeader:
    """
    Read the header of a file.

    Args:
      path: File of the scenarios folder to read.

    Returns:
      The validated header of the file.

    Raises:
      HeaderError: If the file has no header or the header breaks a rule of the header format.
    """

    # Domain(spec.trial-headers):
    # # Scenario header forms
    # Every file of a product's scenarios folder says what it is in a header that is read from its text alone;
    # the file is never run or imported. A file with line comments carries the header in its leading comment
    # lines. An optional interpreter line and an optional encoding line may come first. The next line must be
    # the comment `trial: <role>`, and the comment marker it uses (`#`, `//`, `--` or `;`) is the marker of the
    # whole header. The header goes on over the following lines of the same marker that read `<key>: <value>`
    # with the key `trial`, `part`, `run` or `case`, and ends at the first line that is anything else. A file
    # whose first line is not the role comment has no header. A JSON file has no comments, so it carries the
    # same fields as a `trial` object at the top level of its top-level object: the role is named `role`
    # there, and the cases are a list of strings. Unparsable JSON, a top level that is not an object, and a
    # missing `trial` object each mean no valid header. The three single fields appear at most once and are
    # never empty.

    text = path.read_text(encoding = _ENCODING, errors = _DECODE_ERRORS)

    # a JSON file carries its header as a top-level key, every other file in its leading comment lines
    if path.suffix.lower() == _JSON_SUFFIX:
      return self._validate(self._json_fields(text))
    return self._validate(self._comment_fields(text))

  def _comment_fields(self, text: str) -> dict[ str, list[ str ] ]:
    """
    Collect the header fields from the leading comment lines of a text.

    Args:
      text: Full text of a non-JSON file.

    Returns:
      The values of each header key, in the order the lines give them.

    Raises:
      HeaderError: If the first line is not a `trial:` comment.
    """

    lines = text.splitlines()
    index = 0

    # a shebang and an encoding cookie may precede the header
    if index < len(lines) and lines[index].startswith(_SHEBANG):
      index += 1
    if index < len(lines) and _CODING_RE.match(lines[index]):
      index += 1

    # the first remaining line opens the header with its role, and fixes the comment marker
    first = self._parse_line(lines[index]) if index < len(lines) else None

    # guard: a file whose first line is not a `trial:` comment carries no header
    if first is None or first[1] != _TRIAL:
      raise HeaderError("no header: the first line is not a `trial:` comment")

    # the header goes on over following lines with the same marker and a known key
    marker = first[0]
    fields: dict[ str, list[ str ] ] = { _TRIAL: [ first[2] ] }
    for line in lines[index + 1:]:
      parsed = self._parse_line(line)
      if parsed is None or parsed[0] != marker or parsed[1] not in _LINE_KEYS:
        break
      fields.setdefault(parsed[1], []).append(parsed[2])
    return fields

  @staticmethod
  def _parse_line(line: str) -> tuple[ str, str, str ] | None:
    """
    Split one comment line into its marker, key and value.

    Args:
      line: One line of a file.

    Returns:
      The comment marker, the key and the stripped value, or `None` when the line is not a `<key>: <value>` comment.
    """

    stripped = line.lstrip()
    marker = next((m for m in _MARKERS if stripped.startswith(m)), None)

    # guard: a line without a comment marker is not a header line
    if marker is None:
      return None

    # the body after the marker is a `<key>: <value>` pair
    match = _FIELD_RE.match(stripped[len(marker):].strip())
    if match is None:
      return None
    return marker, match.group(1), match.group(2).strip()

  @staticmethod
  def _json_fields(text: str) -> dict[ str, list[ str ] ]:
    """
    Collect the header fields from the `trial` object of a JSON text.

    Args:
      text: Full text of a JSON file.

    Returns:
      The values of each header key, named as the line-comment header names them.

    Raises:
      HeaderError: If the text is not valid JSON or its `trial` object is missing or malformed.
    """

    try:
      data = json.loads(text)
    except json.JSONDecodeError as exc:
      raise HeaderError(f"not valid JSON: {exc.msg}") from exc

    # guard: only an object can carry a `trial` key
    if not isinstance(data, dict):
      raise HeaderError("no header: the JSON top level is not an object")
    trial = data.get(_TRIAL)

    # guard: the header is the `trial` object
    if trial is None:
      raise HeaderError("no header: the JSON object has no `trial` key")
    if not isinstance(trial, dict):
      raise HeaderError("invalid `trial`: not an object")

    # every key maps onto the line-comment field names, `case` as a list of strings
    fields: dict[ str, list[ str ] ] = {}
    for key, value in trial.items():
      if key not in _JSON_KEYS:
        raise HeaderError(f"invalid `trial`: unknown key `{key}`")
      if key == _CASE:
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
          raise HeaderError("invalid `case`: not a list of strings")
        fields[_CASE] = [ item.strip() for item in value ]
        continue
      if not isinstance(value, str):
        raise HeaderError(f"invalid `{key}`: not a string")
      fields[_TRIAL if key == _ROLE else key] = [ value.strip() ]

    # guard: the role is required in JSON as well
    if _TRIAL not in fields:
      raise HeaderError("invalid `role`: missing")
    return fields

  @staticmethod
  def _validate(fields: dict[ str, list[ str ] ]) -> TrialHeader:
    """
    Check the collected header fields against the header format.

    Args:
      fields: The values of each header key, as the file gave them.

    Returns:
      The header the fields describe.

    Raises:
      HeaderError: If a field is repeated, empty or unknown, or the role lacks a field it needs
        or carries one it must not.
    """

    # Domain(spec.trial-headers):
    # # Scenario roles and their header fields
    # The role of a scenarios-folder file comes from a closed set of five: a scenario, a harness that brings
    # the product up, a launch script, a browser steps file and a support file. The role fixes which header
    # fields the file carries. Only a scenario names a product part, exactly one, and no other role may.
    # A scenario, a launch script and a browser steps file name the command that runs them; for the other
    # roles the command is optional. A scenario and a browser steps file name at least one test case of the
    # release plan; a harness, a launch script and a support file name none. A header that lacks a field its
    # role needs, or carries one its role must not, is invalid.

    # single-valued keys appear once and never empty
    for key in ( _TRIAL, _PART, _RUN ):
      values = fields.get(key, [])
      if len(values) > 1:
        raise HeaderError(f"invalid `{key}`: given more than once")
      if values and not values[0]:
        raise HeaderError(f"invalid `{key}`: empty")
    cases = tuple(fields.get(_CASE, []))
    if any(not case for case in cases):
      raise HeaderError(f"invalid `{_CASE}`: empty")

    # the role is one of the closed set
    role = fields[_TRIAL][0]
    if role not in _ROLES:
      raise HeaderError(f"invalid `{_TRIAL}`: unknown role `{role}`")
    part = fields.get(_PART, [ "" ])[0]
    run = fields.get(_RUN, [ "" ])[0]

    # each role carries exactly the fields it needs
    if role in _PART_ROLES and not part:
      raise HeaderError(f"invalid `{_PART}`: a {role} needs one")
    if role not in _PART_ROLES and part:
      raise HeaderError(f"invalid `{_PART}`: a {role} carries none")
    if role in _RUN_ROLES and not run:
      raise HeaderError(f"invalid `{_RUN}`: a {role} needs one")
    if role in _CASE_ROLES and not cases:
      raise HeaderError(f"invalid `{_CASE}`: a {role} needs at least one")
    if role not in _CASE_ROLES and cases:
      raise HeaderError(f"invalid `{_CASE}`: a {role} carries none")
    return TrialHeader(role = role, part = part, run = run, cases = cases)


class PlanReader:
  """
  Reads the product parts of a standing test plan and the test cases of a release test plan.
  """

  def parts(self, plan: Path) -> set[ str ]:
    """
    Read the parts the standing plan's Regression section names, the reserved smoke part included.

    Args:
      plan: Standing test plan, kept in the product folder whose name the parts are listed under.

    Returns:
      The names of the product parts the plan knows.
    """

    # Domain(spec.test-plans):
    # # Product parts of the standing test plan
    # The standing test plan of a product lists the parts the product is tested by, under its Regression
    # section, which runs to the next heading of the first or second level. Each top-level bullet of the
    # section names a part through the first path in the bullet that runs through the product folder, the
    # folder that holds the standing plan: the part is the name of the asset folder right under the product
    # folder on that path. A bullet with no such path names no part. One part is reserved and always exists,
    # the smoke part, which the plan need not list. A scenario's part is valid when it is one of these.

    product = re.escape(doc_paths.home(plan.resolve()).name)
    path_re = re.compile(r"(?:^|[/`\[(\s])" + product + r"/([\w-]+)(?![\w-]|\.\w)")
    parts = { _SMOKE_PART }

    # each top-level bullet of the section gives the asset folder of its first path through the product folder
    for line in self._section(plan, _REGRESSION):
      if not line.startswith(_BULLET):
        continue
      match = path_re.search(line)
      if match is not None:
        parts.add(match.group(1))
    return parts

  def cases(self, plan: Path) -> list[ str ]:
    """
    Read the test cases of the release plan's Tests section, in plan order.

    Args:
      plan: Release test plan.

    Returns:
      The test case names, in the order the plan lists them.
    """

    # Domain(spec.test-plans):
    # # Test cases of a release test plan
    # The test cases of a release are the third-level headings of the plan's Tests section, which runs to the
    # next heading of the first or second level. A heading is a test case only when its block, up to the next
    # heading, holds a bullet that states the case's type. A heading without one groups cases into a chain
    # and is not a case itself. The name of a case is its heading text, and scenario headers name cases by
    # that text verbatim: the plan and the headers agree when the names are equal after trimming whitespace.

    cases: list[ str ] = []
    heading: str | None = None

    # a `###` heading is a test case once its block carries a type bullet; a chain heading carries none
    for line in self._section(plan, _TESTS):
      if line.startswith(_H3):
        heading = line[len(_H3):].strip()
        continue
      if heading is not None and line.startswith(_TYPE_BULLET):
        cases.append(heading)
        heading = None
    return cases

  @staticmethod
  def _section(plan: Path, title: str) -> list[ str ]:
    """
    Cut one second-level section out of a plan.

    Args:
      plan: Plan to read.
      title: Heading text of the section, without the heading marker.

    Returns:
      The lines under the heading, empty when the plan has no such section.
    """

    lines = plan.read_text(encoding = _ENCODING).splitlines()
    start = next((i + 1 for i, line in enumerate(lines) if line.strip() == _H2 + title), None)

    # guard: a plan without the section has nothing in it
    if start is None:
      return []

    # the section runs to the next `##` or `#` heading
    end = next((i for i in range(start, len(lines)) if lines[i].startswith(( _H2, _H1 ))), len(lines))
    return lines[start:end]


class TrialsIndex:
  """
  Builds the summary of one scenarios folder.
  """

  def __init__(self, folder: Path, *, reader: HeaderReader | None = None) -> None:
    """
    Bind the summary to a scenarios folder.

    Args:
      folder: Scenarios folder to summarise.
      reader: Header reader to use; a default reader is used when omitted.
    """

    self._folder = folder
    self._reader = reader or HeaderReader()

  def files(self) -> list[ str ]:
    """
    List the folder's files the summary reports, relative and sorted.

    Returns:
      The folder-relative POSIX paths of the files, in sorted order.
    """

    found: list[ str ] = []

    # hidden entries, bytecode caches and empty files carry nothing to describe
    for root, dirs, names in os.walk(self._folder):
      dirs[:] = [ d for d in dirs if not d.startswith(_HIDDEN) and d != _PYCACHE ]
      for name in names:
        path = Path(root) / name
        if name.startswith(_HIDDEN) or name.endswith(_PYC_SUFFIX) or path.stat().st_size == 0:
          continue
        found.append(path.relative_to(self._folder).as_posix())
    return sorted(found)

  def render(self, *, parts: set[ str ] | None, cases: list[ str ] | None) -> str:
    """
    Render the summary as markdown.

    Args:
      parts: Parts the standing plan names, or `None` to skip the comparison with the standing plan.
      cases: Cases the release plan names, or `None` to skip the comparison with the release plan.

    Returns:
      The markdown text, ending with a newline.
    """

    headers: dict[ str, TrialHeader ] = {}
    invalid: list[ str ] = []

    # every file is read for its header; a broken one goes to its own list with the reason
    for rel in self.files():
      try:
        headers[rel] = self._reader.read(self._folder / rel)
      except HeaderError as exc:
        invalid.append(f"- `{rel}` — {exc}")

    # the table comes first, then the files without a valid header
    out = [ "## Scenarios", "", "| File | Role | Part | Run | Cases |", "| --- | --- | --- | --- | --- |" ]
    out += [ self._row(rel, header) for rel, header in headers.items() ]
    out += [ "", "## Files without a valid header", "", *(invalid or [ _NONE_LINE ]) ]

    # the parts a scenario names that the standing plan does not
    if parts is not None:
      unknown: dict[ str, list[ str ] ] = {}
      for rel, header in headers.items():
        if header.role == _SCENARIO and header.part not in parts:
          unknown.setdefault(header.part, []).append(rel)
      out += [ "", "## Parts not in the standing plan", "", *self._grouped(unknown) ]

    # the cases headers name against the cases the release plan holds, both ways
    if cases is not None:
      named: dict[ str, list[ str ] ] = {}
      for rel, header in headers.items():
        for case in header.cases:
          named.setdefault(case, []).append(rel)
      extra = { case: files for case, files in named.items() if case not in cases }
      missing = [ f"- {case}" for case in cases if case not in named ]
      out += [ "", "## Cases not in the release plan", "", *self._grouped(extra, code = False) ]
      out += [ "", "## Plan cases no header names", "", *(missing or [ _NONE_LINE ]) ]
    return "\n".join(out) + "\n"

  @staticmethod
  def _row(rel: str, header: TrialHeader) -> str:
    """
    Format one file as a table row.

    Args:
      rel: Folder-relative path of the file.
      header: Header of the file.

    Returns:
      The markdown table row, with pipes in the cells escaped.
    """

    cells = ( rel, header.role, header.part, header.run, _CASE_JOIN.join(header.cases) )
    return "| " + " | ".join(cell.replace(_PIPE, _PIPE_ESCAPED) for cell in cells) + " |"

  @staticmethod
  def _grouped(groups: dict[ str, list[ str ] ], *, code: bool = True) -> list[ str ]:
    """
    Format names with the files that carry them as bullet lines.

    Args:
      groups: Files of each name.
      code: Whether the name is shown as inline code.

    Returns:
      One bullet per name in sorted order, or a single none line when there are no names.
    """

    # guard: an empty group list prints the none line
    if not groups:
      return [ _NONE_LINE ]

    # one bullet per name, its files sorted
    lines = []
    for name in sorted(groups):
      label = f"`{name}`" if code else name
      lines.append(f"- {label} — " + ", ".join(f"`{rel}`" for rel in sorted(groups[name])))
    return lines


def _parser() -> argparse.ArgumentParser:
  """
  Build the command-line parser of the verb.

  Returns:
    The parser for the folder argument and the plan options.
  """

  parser = argparse.ArgumentParser(prog = _PROG)
  parser.add_argument(_ARG_DIR)
  parser.add_argument(_OPT_STANDING)
  parser.add_argument(_OPT_PLAN)
  return parser


def main(argv: list[ str ]) -> int:
  """
  Print the summary of a scenarios folder.

  Notes:
    - Writes the summary to standard output and a usage problem to standard error.

  Args:
    argv: Command-line arguments, without the program name.

  Returns:
    Zero on success, the usage exit code when the arguments, the folder or a plan are invalid.
  """

  # a usage error ends with the code argparse chose, returned instead of raised
  try:
    args = _parser().parse_args(argv)
  except SystemExit as exc:
    return exc.code if isinstance(exc.code, int) else _EXIT_USAGE
  folder = Path(args.dir)

  # guard: the folder and every plan named must exist
  if not folder.is_dir():
    sys.stderr.write(f"not a directory: {args.dir}\n")
    return _EXIT_USAGE
  for plan in ( args.standing, args.plan ):
    if plan is not None and not Path(plan).is_file():
      sys.stderr.write(f"plan not found: {plan}\n")
      return _EXIT_USAGE

  # the plans give the parts and cases the headers are compared with
  reader = PlanReader()
  parts = reader.parts(Path(args.standing)) if args.standing else None
  cases = reader.cases(Path(args.plan)) if args.plan else None
  sys.stdout.write(TrialsIndex(folder).render(parts = parts, cases = cases))
  return _EXIT_OK


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
