---
name: lazy-core.providers
description: "Run when the operator asks to add, change, remove, or list the LLM providers the expert-job runtime can spawn against, to set an API account's weekly limit and prices, to change the percent at which this project stops using a provider, or to see how much of each provider is spent."
argument-hint: "[list|add|update|remove|account|limit] [<provider-name>|<account-name>]"
allowed-tools: Read, Write, AskUserQuestion, Bash(mkdir -p *), Bash(date *), Bash(git rev-parse*), Bash(git check-ignore *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(curl *), Agent
---
# Provider Registry

Manages three records:

- `providers` in the gitignored local overlay: named LLM endpoints (base URL, token variable, four-tier model map, kind of payment) an expert-job spawn can be pointed at instead of Anthropic.
- `provider_accounts` in `~/.claude/lazy.settings.json`: the weekly limit and the prices of the accounts API providers spend under, one record per account for the whole machine.
- `daemon.rate_limit_guard.stop_at_percent` in this project's settings: the spent percent at which the project starts no more jobs of a provider.

Each `providers` entry is a machine fact — the endpoint and its credential name — not a shared team decision, so it lives only in the gitignored local overlay, never in the tracked settings file, and the runtime reads it only from there: a tracked `providers` entry is ignored. Which expert uses which provider is a separate, content-level decision recorded on the expert's own entry and out of scope here. An expert bound to a provider reaches its models only through this tier map: its own `model` field, when set, must be one of the four tier aliases `fable` / `opus` / `sonnet` / `haiku` — any other value (a full model id, a provider-native name, `default`) is refused at dispatch and fails `/lazy-runtime.preflight`.

## Execution discipline (MANDATORY — read before any action)

This skill has 8 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Parse mode and target`
   - `Step 2 — Load current registry`
   - `Step 3 — Mode: list`
   - `Step 4 — Mode: remove`
   - `Step 5 — Mode: add/update/account/limit wizard`
   - `Step 6 — Validate before write`
   - `Step 7 — Write back`
   - `Step 8 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". Steps 3–7 that don't apply to the resolved mode are `skipped — mode is <mode>`; that counts as a valid outcome.
3. **Do not reach Step 8 until every prior step is `completed` or explicitly `skipped` with an outcome.** A still-`pending` step is a bug — stop and execute it first.
4. **Step 8 is a structural verifier.** Its output MUST contain one line per step above. A missing line is a bug.

## Step 1 — Parse mode and target

Parse `$ARGUMENTS`: first token is the mode, one of `list` (default when empty), `add`, `update`, `remove`, `account` (create or edit an account), `limit` (set this project's `stop_at_percent` for one provider). Second token, when present, is the account name in mode `account` and the provider name in every other mode.

- Anything else as the first token → FAIL with usage: `mode must be one of list|add|update|remove|account|limit`.
- A mode other than `list` with no name given → ask for it in Step 5, or in Step 4 for `remove`; don't fail here.

Outcome: `parsed`.

## Step 2 — Load current registry

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get providers)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get providers --scope local)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get provider_accounts --home)
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get daemon --scope merged --key rate_limit_guard)
```

The first call prints the `tracked` view, the second the `local` overlay, each as the section's JSON; the third prints the accounts of the machine (a key starting with `_` is not an account), the fourth the guard block with this project's `stop_at_percent`. Keep both views distinct — the entries reported under `tracked` are a `WARN`: the runtime never reads them, since a job can write the tracked file, and nothing copies them into the overlay. The registry Steps 4–6 work on is the `local` view alone; a tracked entry is listed, never edited or removed here.

Outcome: `loaded (N tracked, M local, K accounts)`.

## Step 3 — Mode: list

Only when mode = `list`.

1. Render one line per provider: `<name>` — `<base_url>` (token_env=`<token_env>`, tiers: fable/opus/sonnet/haiku, billing=`<api|subscription>`, account=`<account>` or codex_home=`<dir>`) `[tracked|local]`. A `tracked`-sourced entry is rendered as its name and `[tracked]` alone, without its URL, token variable or tiers, and with a trailing `WARN: ignored — the runtime reads providers only from .claude/lazy.settings.local.json; register it with /lazy-core.providers add if you want it`. Empty registry → `no providers registered`.
2. Render one line per account: `<account>` — weekly limit, reset, the models it prices, and the providers that name it.
3. Ask how much of each provider is spent, `claude` included:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-usage)
```

   It prints a JSON list and exits 1 when a row carries an `error`; the list is complete either way. Render one line per row:
   - `spent_percent` with values → each window and its percent, beside this project's `stop_at_percent` for the provider (97 when it names none).
   - `spent_percent` empty and `unlimited` false → `percent unknown`.
   - `unlimited` true → `no weekly limit — its spend never stops it`; the fix is `/lazy-core.providers account`.
   - `held_until` set → `jobs wait until <local time>`.
   - `error` set → the message verbatim.
4. Add the line `Sessions started by hand (cld, claude, lazy-claude) are not counted in an API's spend.`

Stop here — do not proceed to Steps 4–6. Continue at Step 7 (skipped) → Step 8.

Outcome: `listed (N entries)` or `skipped — mode is <other>`.

## Step 4 — Mode: remove

Only when mode = `remove`.

1. If no name was given in Step 1, and the registry has more than one entry, ask which one to remove. Context (print before asking) — Where: `/lazy-core.providers · Step 4 — Mode: remove`, target `.claude/lazy.settings.local.json[providers]`; Found: the registry's entries, one line each `<name> — <base_url>`; Why asking: `remove` was invoked without a name; Answers: one option per provider name — the chosen one goes to the confirmation in item 4, nothing written yet. `AskUserQuestion`: header "Which provider", question "Which provider should be removed from .claude/lazy.settings.local.json?", options = provider names, each described by its `base_url`. A single-entry registry with no name given is unambiguous — use it.
2. Name not found in the local registry → FAIL: provider `<name>` is not registered.
3. **Reference check** — load the merged `experts` section (`Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --scope merged)`) and scan every entry's `provider` field for a match. Any hit is informational, never blocking: report `WARN: expert <key> still references provider <name>` for each (both placeholders substituted, not literal).
4. Confirm:

```
Context (print before asking):
- Where: /lazy-core.providers · Step 4 — Mode: remove; target .claude/lazy.settings.local.json[providers.<name>]
- Found: `<name>` — `<base_url>` (token_env=`<token_env>`); experts still referencing it: <list, or none>
- Why asking: removing the entry breaks every expert still pointing at it at dispatch time
- Answers: `remove` — entry dropped from the local overlay in Step 7, never re-asked; `cancel` — nothing written, run ends with outcome `aborted`
AskUserQuestion: header "Remove provider", question "Remove provider `<name>` (`<base_url>`) from .claude/lazy.settings.local.json?", options with descriptions.
```

   `cancel` → outcome `aborted`, skip Steps 5–6, go to Step 7 (skipped).
5. On `remove` → record the removal for Step 7.

Outcome: `removal-confirmed`, `aborted`, or `skipped — mode is <other>`.

## Step 5 — Mode: add/update/account/limit wizard

Only when mode = `add`, `update`, `account` or `limit`. Items 1–5 belong to `add` and `update`, item 6 to `account` and to an `add` / `update` that names an undeclared account, item 7 to `limit`.

1. If no name was given in Step 1, ask for it. Context (print before asking) — Where: `/lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard`, target `.claude/lazy.settings.local.json[providers]`; Found: registered names `<list, or none>`; Why asking: `<add|update>` was invoked without a name; Answers: free-form text becomes the entry key, validated in Step 6, written in Step 7. `AskUserQuestion`: header "Provider name", question "Which provider name should this `<add|update>` target in .claude/lazy.settings.local.json?" (free-form text).
2. `add` with a name already in the local registry, or `update` with a name absent from it:

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target .claude/lazy.settings.local.json[providers.<name>]
- Found: mode `<add|update>`, but `<name>` is <already registered — `<base_url>` | not registered>
- Why asking: the mode and the registry disagree — creating or overwriting silently would hide a typo
- Answers: `<switch to update | register it as new>` — wizard continues in the other mode for `<name>` (fields pre-filled from the existing entry on update), nothing written yet; `pick a different name` — item 1 re-asked for a new name, nothing written yet
AskUserQuestion: header "Name conflict", question "Provider `<name>` is <already registered | not registered> in .claude/lazy.settings.local.json — <switch to update | register it as new>, or pick a different name?", options with descriptions.
```

3. Ask one question at a time, pre-filling each field's current value as the default when in `update` on an existing entry of the local registry. A tracked entry never supplies a value or a default: a job may have written it, so the operator types every field. One context block, filled per field:

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target .claude/lazy.settings.local.json[providers.<name>.<field>]
- Found: current value `<value, or (unset)>`
- Why asking: an endpoint, its credential variable, and its model names are machine facts nothing on disk can derive
- Answers: free-form text — becomes the field's value in the candidate entry, validated in Step 6, written in Step 7 only if every check passes; asked again on every `update`
AskUserQuestion: header "<field>", question "<field> for provider `<name>` in .claude/lazy.settings.local.json? (current: <value, or unset>)" plus the field's note below, free-form text.
```
   - **base_url** — the endpoint's base URL. Note in the question body: the current `claude` CLI rejects non-`claude-*` model names against a public `ANTHROPIC_BASE_URL` before any network call (localhost is exempt) — a provider that isn't `api.anthropic.com` and isn't a local proxy (`http://localhost:<port>` / `http://127.0.0.1:<port>`) will fail to spawn regardless of what this wizard writes.
   - **token_env** — the environment variable name carrying the credential (never the credential itself).
   - **fable**, **opus**, **sonnet**, **haiku** — one model-name string each, in that order.
4. Ask how the provider is paid, then the one field that kind needs:

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target .claude/lazy.settings.local.json[providers.<name>.billing]
- Found: current value `<api | subscription | (unset, read as api)>`; accounts on this machine: <list, or none>
- Why asking: the kind of payment decides how the provider's spend is measured and when its jobs stop, and nothing on disk tells it
- Answers: `api` — paid per token, the runtime counts dollars under an account; `subscription` — a ChatGPT subscription, the runtime asks its login for the spent percent. Written as `billing` in Step 7, asked again on every `update`
AskUserQuestion: header "Billing", question "How is provider `<name>` in .claude/lazy.settings.local.json paid — per token, or by a ChatGPT subscription?", options `api` / `subscription` with the descriptions above.
```
   - `api` → ask **account** with the block of item 3: the name of a record in `provider_accounts` (letters, digits, `.`, `_`, `-`). Note in the question body: projects that name one account share its limit; an empty answer leaves the key out, and the provider's spend is then neither counted nor limited. A name absent from the accounts loaded in Step 2 → collect it now through item 6.
   - `subscription` → ask **codex_home** with the block of item 3: the login directory of the ChatGPT account. Note in the question body: it is a directory of its own, never the one the operator's interactive `codex` uses. When the login does not exist yet, print `mkdir -p <dir>` and `CODEX_HOME=<dir> codex login` for the operator to run in a terminal and wait for their word; never run the login, and never list or read a file of that directory.
5. Assemble the candidate entry: `{base_url, token_env, models: {fable, opus, sonnet, haiku}, billing}` plus `account` or `codex_home` when collected.
6. Account wizard. With no name given in mode `account`, ask for it with the block below, field `name`. Then ask one question at a time, the current value shown when the account exists. The operator supplies every number: never propose, look up, or fill in one, and never carry a price from one model to another.

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target ~/.claude/lazy.settings.json[provider_accounts.<account>.<field>]
- Found: current value `<value, or (unset)>`; providers of this checkout naming the account: <list, or none>
- Why asking: the limit, its reset and the prices are the operator's agreement with the provider, and the runtime has no default for any of them
- Answers: free-form text — becomes the field's value in the candidate account, validated in Step 6, written in Step 7 for every project of this machine; asked again on every edit
AskUserQuestion: header "<field>", question "<field> for account `<account>` in ~/.claude/lazy.settings.json? (current: <value, or unset>)" plus the field's note below, free-form text.
```
   - **weekly_limit_usd** — dollars per week, above 0. An empty answer leaves the key out: the spend is counted and never stops the provider.
   - **week_resets_at** — any one moment at which the week resets, ISO 8601 with an offset, such as `2026-01-05T00:00:00+03:00`. Asked only when a limit was given.
   - **prices_usd_per_mtok** — one question per distinct model name the providers naming this account use: four prices in dollars per million tokens, in the order `input`, `cache_read`, `cache_write`, `output`. Required for every model when a limit was given; without a limit an empty answer leaves the model out. With no provider naming the account yet, ask for the model names first.

   Assemble the candidate account: the collected keys, and every price the existing record holds for another model unchanged.
7. Limit wizard. The provider is the name from Step 1; with none given, ask for it as item 1 does, among `claude` and the local registry. Then:

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target daemon.rate_limit_guard.stop_at_percent.<name> of this project
- Found: current boundary `<percent, or (unset, 97)>`; spent now: `<percent by window, or unknown>`
- Why asking: how much of the provider this project may use before it leaves the rest to other projects is the operator's choice
- Answers: free-form text — a number above 0 and up to 100, written in Step 7; `default` — the key is removed and the boundary is 97
AskUserQuestion: header "Stop at percent", question "At what spent percent should this project stop starting jobs of provider `<name>`? (current: <percent, or unset = 97>)", free-form text.
```

```
Context (print before asking):
- Where: /lazy-core.providers · Step 5 — Mode: add/update/account/limit wizard; target daemon.rate_limit_guard.stop_at_percent.<name>
- Found: the key now stands in: <tracked | local | both | neither>
- Why asking: the two settings files reach different checkouts, and a local value goes before a tracked one
- Answers: `tracked` — .claude/lazy.settings.json, reaches every checkout of the project, the daemon's included, once committed and pulled; `local` — .claude/lazy.settings.local.json, this checkout alone, at once
AskUserQuestion: header "Where to write", question "Write the boundary of provider `<name>` to the project's tracked settings or to this checkout's local overlay?", options `tracked` / `local` with the descriptions above.
```

Outcome: `collected` or `skipped — mode is <other>`.

## Step 6 — Validate before write

Only when mode = `add`, `update`, `account` or `limit`. Every check below fails closed — the first failing check aborts with its message; no entry is written. Items 1–3 run for `add` and `update`, item 4 whenever Step 5 collected an account, item 5 whenever a provider and its account are both known, item 6 for `limit`.

1. **Structural checks** — run the core CLI's `provider-validate` verb (it calls `provider_env.validate_entry`, the same disk-free function `resolve_provider` calls at dispatch time), so the wizard's checks can never drift from the runtime's:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-validate '<name>' --entry '<entry-json>')
```

   The verb prints a JSON list of error strings (`[]` when valid). Any non-empty result → FAIL, list every message verbatim, no write.

2. **Token variable presence** — run the core CLI's `provider-token` verb (it reuses `provider_env.resolve_token`, same env-then-`~/.claude/.env` precedence the runtime uses) rather than re-implementing the lookup. It prints a presence verdict only — never the token itself, which would otherwise sit in the tool-call transcript:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-token '<token_env>')
```

   `missing` → FAIL: token variable `<token_env>` not found in the environment or `~/.claude/.env`.

3. **Liveness probe** — resolve the token inline via command substitution (`provider-token --print`) so the literal value never appears in the Bash call or its output:

```
Bash(curl -sS -m 10 -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-token '<token_env>' --print)" '<base_url>/v1/models')
```

   Anything other than `200` → FAIL: endpoint `<base_url>`/v1/models returned `<code>`, expected 200 (or `curl` itself failing → endpoint `<base_url>` unreachable). Reiterate the CLI's localhost/api.anthropic.com constraint from Step 5 if the base URL is neither.

4. **Account shape** — the core CLI's `provider-account-validate` verb prints a JSON list of error strings the same way; any non-empty result → FAIL, list every message verbatim:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" provider-account-validate '<account>' --entry '<account-json>')
```

5. **Prices cover the models** — the account has `weekly_limit_usd`: every model name in the `models` map of each provider naming the account, the candidate entry included, needs its four prices in the account. A model without them → FAIL naming the model; ask for its prices through Step 5 item 6. The verb of item 4 does not see the provider, so this check is made here.
6. **Boundary** — the answer is `default` or a number above 0 and up to 100. Anything else → FAIL: the runtime refuses such a value and starts no expert job.

Outcome: `validated` or `skipped — mode is <other>`; a FAIL here ends the run with no write (report the failing check(s) and stop before Step 7).

## Step 7 — Write back

Applies to `add`, `update`, `account`, `limit` (validated in Step 6), and `remove` (confirmed in Step 4). Skipped for `list`.

1. **Gitignore check** — before a write to the local overlay only: `Bash(git check-ignore -q -- .claude/lazy.settings.local.json)`. Exit 1 (not ignored) → STOP, do not write, report: `.claude/lazy.settings.local.json` is not gitignored — add it to `.gitignore` before this skill can write provider entries (they may carry machine-local endpoint facts).
2. For a collected account, write it first, so a provider never names an account that is not there:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set provider_accounts --key '<account>' --value '<account-json>' --home)
```

3. Read-modify-write, touching only the `providers` key — every other section in the local overlay file is preserved untouched. For `add`/`update`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set providers --key '<name>' --value '<entry-json>' --scope local)
```

   For `remove`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set providers --key '<name>' --delete --scope local)
```

   The verb prints `{"status":"written",...}`; with `--scope local` it creates the local overlay file when absent and never touches the tracked file.

4. For `limit`, with `--scope` from the operator's answer; `default` passes `--delete` in place of `--value <percent>`:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-set daemon --key 'rate_limit_guard/stop_at_percent/<name>' --value <percent> --scope <tracked|local>)
```

5. Run `provider-usage` as Step 3 does and keep the row of the provider just written, or of each provider naming the account. A row with an `error` is reported verbatim beside the written result; nothing is rolled back.

Outcome: `written (<name> added|updated)`, `written (<name> removed)`, `written (account <account>)`, `written (<name> stops at <percent>)`, or `skipped — mode is list`.

## Step 8 — Report

One line per step in the canonical list, with its outcome word. For `add`/`update`/`remove`/`account`/`limit` add a final summary line naming the provider or the account and the resulting state, with its line of spent percent from Step 7; for `list`, the rendered lines from Step 3. A `limit` written to the tracked file is left uncommitted, and the summary says so.

## Failure modes

- **"mode must be one of list|add|update|remove|account|limit"** — first argument isn't a recognised mode → re-run with a valid one, or omit for `list`.
- **"provider `<name>` is not registered"** — `remove` (or `update` used on a name that doesn't exist) named a provider not in the local registry → check `/lazy-core.providers list` for the actual names.
- **"`base_url` is required" / "`token_env` is required"** — the wizard left a mandatory field empty → re-run and answer both.
- **"models must cover tiers [...]"** — one or more of `fable`/`opus`/`sonnet`/`haiku` is missing or blank → supply all four.
- **"provider name 'claude' is reserved for the Claude subscription"** — `add` / `update` was given the name `claude` → pick another name; to run an expert on the subscription set its `provider` to `claude` instead.
- **"claude-\* literal in tiers [...]"** — a tier was given a `claude-*` model name, which cannot pass through a foreign endpoint or the local proxy → use the provider's own model identifier.
- **"expert ... model ... must be one of the tier aliases"** at dispatch or in preflight — an expert bound to a provider pins `model` to something other than `fable` / `opus` / `sonnet` / `haiku` → set the expert's `model` to a tier alias (or drop it and let its agent's tier apply), and put the provider's own model name into this registry's tier map instead.
- **"tiers [...] use the interactive openai/ route"** — a tier value starts with `openai/`, the proxy's route for the operator's own interactive key → name the model by its runtime route, such as `rt-openai/<model>`.
- **"billing must be one of [...]" / "codex_home is required for subscription billing" / "\<key\> does not belong to \<billing\> billing"** — the payment fields do not fit together → `api` takes `account`, `subscription` takes `codex_home`, never the other's key.
- **"weekly_limit_usd needs week_resets_at"** and the other messages of `provider-account-validate` — the account record is incomplete or holds an unknown key → re-run `/lazy-core.providers account <account>`.
- **"the account is not declared in ~/.claude/lazy.settings.json"** (a `provider-usage` row) — the provider names an account this machine has no record of → `/lazy-core.providers account <account>`.
- **"no price for [...] of provider ..."** (a `provider-usage` row) — the account has a limit and a model of the provider has no price → `/lazy-core.providers account <account>` and give the prices.
- **"token variable `<token_env>` not found in the environment or ~/.claude/.env"** — neither location defines it → export it or add it to `~/.claude/.env`, then retry.
- **"endpoint ... returned \<code\>, expected 200" / "endpoint ... unreachable"** — the base URL doesn't answer `/v1/models` with a 200 for this token → check the URL and the token, or if the endpoint is a public Anthropic-compatible host that isn't `api.anthropic.com`, point it at a local proxy instead (the `claude` CLI rejects non-`claude-*` model names against public base URLs before making the call; only `localhost`/`127.0.0.1` and `api.anthropic.com` are exempt).
- **".claude/lazy.settings.local.json is not gitignored"** — the local overlay path was removed from `.gitignore` or never added → restore the `.gitignore` entry before retrying; this skill refuses to write machine-local endpoint facts into a path git would track.

## Switching an expert between the Claude subscription and a provider

- Expert to move to the Claude subscription: set `"provider": "claude"` on its entry in `.claude/lazy.settings.local.json` (a local value replaces a tracked one). Its `model` may then be a full model name.
- Expert to move back to a provider: set `"provider"` to the provider's registered name; its `model`, when set, must be a tier alias.
- Provider name `claude` in `add` / `update`: refuse it, `claude` is reserved for the Claude subscription; ask for another name.
- Expert with no `provider` key: runs on the Claude subscription, same as `"provider": "claude"`.

## When a provider is spent, refuses, or does not answer

A provider's stop holds its own jobs only. They stay queued with their attempt unspent; the jobs of every other provider, routines without a model and git sync go on, and the daemon is not halted.

- Spent percent at or above this project's `stop_at_percent`, 97 when it names none: jobs wait until the window resets, the boundary is raised, or the operator releases the provider with `/lazy-runtime.recover`.
- API without a weekly limit: nothing stops it by spend; only a refusal does.
- Provider-bound run exits non-zero after HTTP 429 retries (balance exhausted, quota, suspended key): the provider is held for 30 minutes, then one job tries again; a warning `provider-hold:<repo>/<provider>` stands meanwhile.
- Provider does not answer or returns a server error: held for 5 minutes the first time, for 30 when it repeats in a row.
- Provider accepts requests again: the next try succeeds, and the stop and its warning end by themselves.
- Provider still refuses: it is held for another 30 minutes; refill the balance or switch the expert off the provider (section above).
- Other runtimes on the host: a refusal or an outage is written only into this runtime's state; the spent percent of an account is shared by all of them, and each judges it by its own boundary.
- Run exits zero after retrying through 429 frames: job closes as usual, no stop.
- ChatGPT login does not answer, or `codex` is not installed: the percent is unknown, one warning `provider-usage:<repo>/<provider>` stands, its jobs go on, and routines with `run_when` on it do not run.

## What the spend counts

- Counted: every session the runtime runs on an API provider that names an account — experts, their subagents, failed and repeated runs, preflight probes. The ledger is one per account and machine.
- Not counted: sessions the operator starts by hand (`cld`, `claude`, `lazy-claude`), and spend on another machine. The provider's own bill may therefore be higher than the percent shown.
- `lazy-claude` reads no setting of this skill: it always runs on the Claude subscription and holds at a fixed 97 percent.

## Notes

- **Endpoints are local-only by design**: a provider entry never goes into `.claude/lazy.settings.json`; the one key this skill may write there is a boundary in `stop_at_percent`, when the operator picks the tracked file. A `tracked`-sourced entry surfaced in Step 2/3 was written by hand outside this skill; the runtime ignores it, `/lazy-core.setup` and `/lazy-core.audit` report it, and only the operator registers the provider, through `add`.
- **Assigning a provider is out of scope** — that's the `provider` key on the expert's own `experts{}` entry or on a routine (`/lazy-routine.register`), a content decision made where the expert or the routine is configured, not here.
