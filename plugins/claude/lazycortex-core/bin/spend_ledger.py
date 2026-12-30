"""
Host-local journal of what the runtime's own sessions spent under each account of an API provider.

One append-only file per account, shared by every checkout on this machine, so the spend of all projects of an account
adds up in one place.
"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import time
from pathlib import Path

# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from constants import AccountKey  # pylint: disable=import-error
# waiver: bare-name sibling import (flat bin/), resolved at runtime via sys.path; not statically resolvable
from provider_accounts import WEEK_SEC, compute_cost, is_account_name  # pylint: disable=import-error

from typing import TYPE_CHECKING
if TYPE_CHECKING:
  from collections.abc import Iterator


# The ledger directory under the host's cache directory
LEDGER_REL = "lazycortex/spend"
# How long an entry is kept: the running week and enough before it to look back
_KEEP_SEC = 5 * WEEK_SEC
# The suffix of the file a writer locks while it changes an account's ledger
_LOCK_SUFFIX = ".lock"

# The per-model usage fields of a result frame, by the price each is paid at
_RESULT_FIELDS = {
  AccountKey.PRICE_INPUT: "inputTokens", AccountKey.PRICE_CACHE_READ: "cacheReadInputTokens",
  AccountKey.PRICE_CACHE_WRITE: "cacheCreationInputTokens", AccountKey.PRICE_OUTPUT: "outputTokens",
}
# The usage fields of one assistant message, by the price each is paid at
_MESSAGE_FIELDS = {
  AccountKey.PRICE_INPUT: "input_tokens", AccountKey.PRICE_CACHE_READ: "cache_read_input_tokens",
  AccountKey.PRICE_CACHE_WRITE: "cache_creation_input_tokens", AccountKey.PRICE_OUTPUT: "output_tokens",
}


# ----------------------------------------------------------------------------------------
class SpendKey:
  """
  Keys of one ledger line.

  Attributes:
    AT: The epoch-second time the session's spend was recorded.
    REPO: The name of the checkout the session ran in.
    SOURCE: What ran the session, for whoever reads the ledger.
    PROVIDER: The provider name the project uses.
    MODEL: The provider's own model name the tokens were priced as.
    STARTED_ON: The provider's model the session was started on.
    TOKENS: The token counts by the price each is paid at.
    USD: The cost at the prices of the moment, or None when the account had none for the model.
  """

  # The epoch-second time the session's spend was recorded.
  AT = "at"
  # The name of the checkout the session ran in.
  REPO = "repo"
  # What ran the session, for whoever reads the ledger.
  SOURCE = "source"
  # The provider name the project uses.
  PROVIDER = "provider"
  # The provider's own model name the tokens were priced as.
  MODEL = "model"
  # The provider's model the session was started on.
  STARTED_ON = "started_on"
  # The token counts by the price each is paid at.
  TOKENS = "tokens"
  # The cost at the prices of the moment, or None when the account had none for the model.
  USD = "usd"


def ledger_path(account: str) -> Path:
  """
  Locate the spend ledger of an account.

  Args:
    account: The account's name.

  Returns:
    The ledger file under the host's cache directory; the file may not exist yet.

  Raises:
    ValueError: If `account` is not a usable account name.
    RuntimeError: If no cache directory is set and the home directory cannot be determined.
  """

  # guard: the name becomes a file name, so it may not leave the ledger directory
  if not is_account_name(account):
    raise ValueError(f"unusable account name {account!r}")
  # waiver: environment-variable name, not a domain key
  base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
  # waiver: filesystem suffix idiom, not a domain key
  return Path(base) / LEDGER_REL / f"{account}.jsonl"


def extract_usage(stdout: str) -> dict[str, dict[str, int]]:
  """
  Total the tokens a session was served, by model.

  Args:
    stdout: The stream-json output of the session, possibly empty or cut off.

  Returns:
    Token counts by price key for each model name; a model that was served no token is left out.
  """

  # Domain(runtime.providers):
  # # What an API session costs
  # Every session the runtime starts is paid for, whether its job succeeded, failed or was stopped, and so are the
  # retries and the subagents inside it. Four kinds of tokens have prices of their own: fresh input, input read
  # from the cache, input written to it, and output. A session that reported its total is counted by it, and the
  # messages printed after the last total are added. Sessions an operator starts by hand are not counted, since
  # the runtime never sees them, so the real spend of the account may be higher than the counted one.

  # limit: a session killed inside a turn has printed only the first output count of its last messages, so its output
  # tokens are counted low; read the provider's own usage report if the gap ever matters
  closed: dict[str, dict[str, int]] = {}
  open_messages: dict[str, tuple[str, dict[str, int]]] = {}
  for frame in _iter_frames(stdout):
    # waiver: external Claude Code stream-json field names and values, not internal keys
    kind = frame.get("type")

    # the result frame carries the session's running total per model, subagents included, so it replaces everything
    # the messages before it added up to
    # waiver: external Claude Code stream-json field names and values, not internal keys
    if kind == "result" and isinstance(frame.get("modelUsage"), dict) and frame["modelUsage"]:
      # waiver: external Claude Code stream-json field name, not an internal key
      closed = { model: _read_tokens(usage, _RESULT_FIELDS) for model, usage in frame["modelUsage"].items() }
      open_messages = {}

    # one message is printed once per content block, each time with its usage, so the last print of an id counts
    # waiver: external Claude Code stream-json field names and values, not internal keys
    elif kind == "assistant" and isinstance(message := frame.get("message"), dict):
      # waiver: external Claude Code stream-json field names, not internal keys
      open_messages[str(message.get("id"))] = (
        str(message.get("model") or ""), _read_tokens(message.get("usage"), _MESSAGE_FIELDS))

  # the messages after the last closed turn are added to its total
  total = { model: dict(tokens) for model, tokens in closed.items() }
  for model, tokens in open_messages.values():
    bucket = total.setdefault(model, dict.fromkeys(AccountKey.PRICE_KEYS, 0))
    for key, count in tokens.items():
      bucket[key] += count
  return { model: tokens for model, tokens in total.items() if any(tokens.values()) }


def record(account_name: str, account: dict, stdout: str, *, repo: Path, provider: str, model: str,
           source: str) -> float:
  """
  Add what a session spent to the ledger of its account.

  Guarantees:
    - Every session's tokens are written down, with no cost when no price of the account applies to the model, so a
      price set later in the week still counts them.

  Notes:
    - Appends to the account's ledger, shared by every checkout on this machine, and drops the lines past their
      keeping time.
    - Waits while another writer changes the same ledger.
    - Writes nothing for a session that was served no token.

  Args:
    account_name: The account's name.
    account: The validated account block, whose prices value the tokens.
    stdout: The stream-json output of the session.
    repo: The checkout the session ran in.
    provider: The provider name the project uses.
    model: The provider's model the session was started on; it prices a reported name the account has no price for.
      Under a weekly limit, when neither name has a price, the dearest price of the account stands in.
    source: What ran the session.

  Returns:
    The cost of the session in dollars, counting only the tokens that could be priced.

  Raises:
    ValueError: If there is spend to write and `account_name` is not a usable account name.
    OSError: If the ledger cannot be read or written.
    RuntimeError: If the cache directory cannot be determined.
  """

  # Contract:
  # Every session's tokens are written down. Tokens nobody can price carry no cost, so a price set later in the week
  # still counts them; under a weekly limit the account's dearest price stands in, so no token is spent for nothing.

  usage = extract_usage(stdout)

  # guard: the session was served nothing, so it cost nothing
  if not usage:
    return 0.0

  # one line per model the session used
  now = time.time()
  lines = []
  total = 0.0
  for used, tokens in usage.items():
    priced = _find_priced_name(account, tokens, used, model)
    usd = None if priced is None else compute_cost(tokens, account[AccountKey.PRICES][priced])
    total += usd or 0.0
    lines.append({
      SpendKey.AT: now, SpendKey.REPO: repo.name, SpendKey.SOURCE: source, SpendKey.PROVIDER: provider,
      SpendKey.MODEL: priced or used, SpendKey.STARTED_ON: model, SpendKey.TOKENS: tokens, SpendKey.USD: usd,
    })
  _append(ledger_path(account_name), lines, now)
  return total


def read_spent(account_name: str, account: dict, start: float, end: float) -> tuple[float, float | None]:
  """
  Sum what was spent under an account within a span of time.

  Tokens recorded without a cost are valued at the prices the account has now; under a weekly limit a name with no
  price is valued at the dearest one.

  Args:
    account_name: The account's name.
    account: The validated account block.
    start: Start of the span in epoch seconds, included.
    end: End of the span in epoch seconds, excluded.

  Returns:
    The spend in dollars, and the time of the latest recorded session in the span or `None` when it holds none.

  Raises:
    ValueError: If `account_name` is not a usable account name.
    OSError: If the ledger cannot be read.
    RuntimeError: If the cache directory cannot be determined.
  """
  spent = 0.0
  last: float | None = None
  for entry in _read_lines(ledger_path(account_name)):
    at = entry[SpendKey.AT]

    # guard: another week's spend
    if not start <= at < end:
      continue
    usd = entry.get(SpendKey.USD)

    # tokens recorded before the account had prices are paid at the prices it has now
    if usd is None:
      tokens = entry.get(SpendKey.TOKENS) or {}
      priced = _find_priced_name(account, tokens, entry.get(SpendKey.MODEL), entry.get(SpendKey.STARTED_ON))
      usd = None if priced is None else compute_cost(tokens, account[AccountKey.PRICES][priced])
    spent += usd or 0.0
    last = at if last is None else max(last, at)
  return spent, last


def _find_priced_name(account: dict, tokens: dict[str, int], used: str | None, started_on: str | None) -> str | None:
  """
  Name the price of an account that a model's tokens are valued at.

  The reported name is taken when it has a price, else the model the session was started on. Under a weekly limit
  the dearest price for these tokens stands in when neither has one.

  Args:
    account: The validated account block.
    tokens: The token counts to value.
    used: The model name the session reported, or None.
    started_on: The model the session was started on, or None.

  Returns:
    The name whose price applies, or None when the tokens cannot be priced.
  """
  prices = account[AccountKey.PRICES]

  # a name the account has no price for is most likely another spelling of the model the session was started on
  for name in (used, started_on):
    if name in prices:
      return name

  # guard: nothing is limited, so tokens nobody can price wait for a price of their own
  if not prices or account.get(AccountKey.WEEKLY_LIMIT_USD) is None:
    return None

  # under a limit the dearest price stands in, so no model spends for nothing
  return max(prices, key = lambda name: compute_cost(tokens, prices[name]))


def _iter_frames(stdout: str) -> Iterator[dict]:
  """
  Read the JSON objects of a line-per-object text.

  Args:
    stdout: The text, possibly empty.

  Yields:
    Each line that holds a JSON object, in order; other lines are skipped.
  """

  # a line that is no JSON object is no frame; a frame may carry any other line separator inside its text
  for line in (stdout or "").split("\n"):
    try:
      frame = json.loads(line)
    except ValueError:
      continue
    if isinstance(frame, dict):
      yield frame


# waiver: `object` is the honest type, the value comes from another program's JSON and is narrowed inside
def _read_tokens(usage: object, fields: dict[str, str]) -> dict[str, int]:
  """
  Read the token counts of one usage block.

  Args:
    usage: The usage block as the other program printed it.
    fields: The name of the block's field by price key.

  Returns:
    The count of every price key in `fields`, 0 where the block holds no positive whole number.
  """

  # a field the frame leaves out, or fills with anything but a count, adds nothing
  source = usage if isinstance(usage, dict) else {}
  return {
    key: value if isinstance(value := source.get(field), int) and not isinstance(value, bool) and value > 0 else 0
    for key, field in fields.items()
  }


def _read_lines(path: Path) -> list[dict]:
  """
  Read the usable entries of a ledger.

  Args:
    path: The ledger file.

  Returns:
    The entries that carry a numeric time, in file order; empty when the file does not exist.

  Raises:
    OSError: If the file cannot be read.
  """

  # guard: nothing was ever spent under the account
  if not path.exists():
    return []

  # a torn line is skipped, the rest of the ledger still counts
  entries = []
  # waiver: stdlib decode-error mode, not a domain constant
  for entry in _iter_frames(path.read_text(encoding = "utf-8", errors = "replace")):
    at = entry.get(SpendKey.AT)
    if isinstance(at, (int, float)) and not isinstance(at, bool):
      entries.append(entry)
  return entries


def _append(path: Path, lines: list[dict], now: float) -> None:
  """
  Add lines to a ledger and drop the entries past their keeping time.

  Args:
    path: The ledger file; its directory is created when missing.
    lines: The entries to add.
    now: The current time in epoch seconds, the keeping time counts back from it.

  Raises:
    OSError: If the ledger or its lock file cannot be read or written.
  """
  path.parent.mkdir(parents = True, exist_ok = True)
  text = "".join(json.dumps(line) + "\n" for line in lines)

  # writers of every checkout take turns, so a cleaning never drops a line another one is adding
  # waiver: stdlib file-mode idiom
  with open(path.with_name(path.name + _LOCK_SUFFIX), "a", encoding = "utf-8") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    entries = _read_lines(path)

    # nothing is past its keeping time: the lines are added at the end
    if not entries or entries[0][SpendKey.AT] >= now - _KEEP_SEC:
      # waiver: stdlib file-mode idiom
      with open(path, "a+b") as ledger:
        # a line torn by a crash is closed first, so it never swallows the one added after it
        torn = ledger.tell() > 0 and ledger.seek(-1, os.SEEK_END) >= 0 and ledger.read(1) != b"\n"
        ledger.write((("\n" if torn else "") + text).encode("utf-8"))
      return

    # the lines past their keeping time go in one atomic replace
    kept = "".join(json.dumps(entry) + "\n" for entry in entries if entry[SpendKey.AT] >= now - _KEEP_SEC)
    # waiver: temp-file naming idiom, not a domain constant
    fd, tmp = tempfile.mkstemp(prefix = ".spend.", suffix = ".tmp", dir = str(path.parent))
    try:
      # waiver: stdlib file-mode idiom
      with os.fdopen(fd, "w", encoding = "utf-8") as ledger:
        ledger.write(kept + text)
      os.replace(tmp, path)
    except OSError:
      Path(tmp).unlink(missing_ok = True)
      raise
