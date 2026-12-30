---
description: Schema reference for `lazy.settings.json` consumers — section ownership, per-section `_version` invariant, helper module, and the migration ladder.
---
# lazy-core.settings

Architecture reference for `lazy.settings.json` consumers. Audience: plugin authors who need to read or write settings from their own code.

---

## 1. The helper module

```python
from lazy_settings import load_section, save_section
```

The helper lives in `plugins/claude/lazycortex-core/bin/lazy_settings.py`. Consumers must add that directory to `sys.path` before importing.

**In skill prose** a skill never imports the helper — it runs the core CLI verbs that wrap it (`lazy-core.skill-writing` § 13). `<core-cli>` stands for the core plugin's `bin/lazycortex-core` file, run through the interpreter as every verb is:

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get <section> [--key a/b/c] [--scope tracked|local|merged] [--home]
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-set <section> --key a/b/c --value <json> [--delete] [--scope tracked|local] [--home]
```

`--scope` picks the layer (`tracked` is the default and the read-modify-write layer, `merged` folds the local overlay in for reads only), `--home` targets `~/.claude/lazy.settings.json`, and `settings-set` without `--key` still takes a whole section object on stdin.

**In hook scripts** (file-based Python):

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "bin"))
from lazy_settings import load_section, save_section
```

`CLAUDE_PLUGIN_ROOT` resolves to the lazycortex-core plugin cache dir at runtime. Hook scripts typically know their own location via `__file__` and walk up to `bin/`.

---

## 2. Per-section `_version` invariant

A **versioned** section is a flat top-level key whose dict carries an `_version: int` field. `load_section(path, "<key>")` reads each section directly off the top-level JSON. Example:

```json
{
  "daemon": {
    "_version": 4,
    "git": { ... },
    "polling_interval_sec": 5,
    "stream_idle_timeout_sec": 900,
    "stream_max_retries": 3
  },
  "routines": {
    "_version": 7,
    "lazy-expert.pump": { ... }
  },
  "external_dirs": {
    "_version": 1,
    "paths": [ ... ]
  }
}
```

Sections are **owned by individual plugins** and migrate independently. There is no global settings version — the root `version` field is legacy (written by pre-A1 code). `load_section` is a pure read and never migrates: it returns the section exactly as it sits on disk, a stale `_version` or a legacy root `version` included. Migration is an explicit install / doctor-side step — `migrate_all`, reached through the `lazy_settings.py migrate` subcommand that `/lazy-core.setup` runs as its Step 0 — and it is there that a root `version` is pushed down to per-section `_version` on all existing sections and the root key removed. The daemon's read path never migrates or writes the settings file.

**Keys read from the local overlay alone.** A few keys let the daemon, which runs outside the sandbox, run code or hand a token away, and a job can write the tracked file of the daemon's checkout. These keys are read only from the local overlay `.claude/lazy.settings.local.json`; `load_section` drops their tracked values before it merges, and `settings-set` refuses a tracked write that sets or changes one (`--scope local` writes it):

| Key | What it controls |
|---|---|
| `sandbox` (the whole section) | the confinement of every job: its switches, path lists, network allowlist and excluded commands |
| `daemon.git.worktree_bootstrap_cmd` | the shell command the pump runs in a fresh job worktree |
| `daemon.git.post_push_hook` | the shell command the daemon runs after a push that advanced origin |
| `daemon.git.allowed_hooks` | the git hooks of the checkout that run on the daemon's own commits |
| `daemon.supervisor` (the whole block) | how the supervisor unit starts the daemon (`dev_mode`, `login_shell`, `env_files`, `start_at_boot`, …) |
| `daemon.token_env` | the variable holding the daemon's OAuth token |
| `providers` (the whole section) | the endpoints and token variables expert jobs spawn against |
| `live_session` (the whole section) | whether a test job may start a live Claude session outside its sandbox, and what that session may reach |
| `external_dirs.root` | where the declared external directories are linked from |
| `external_dirs.confirmed` | which declared external directories jobs may write |

One more key counts from the local overlay with an exception: `routines.<name>.command`. In the tracked file it runs only when an installed plugin declared that command as a routine; any other command runs only from the overlay, and there it replaces the tracked one whole. The rules and a full example: `lazy-core.routine-commands.md`.

The list is `LOCAL_ONLY_KEYS` in `bin/lazy_settings.py`. A value of one of them recorded in the tracked file enables nothing, and no code copies it into an overlay: a job could write it there, and a copy would turn its text into the operator's consent. Only the operator enables such a key, in the local overlay of the checkout that needs it — the daemon's checkout for whatever governs jobs.

- `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-ignored --cwd <repo-root>` prints `{"ignored": [...], "file": ...}`, the dotted names without their values, and exits 0 while any such key is recorded, 1 when none is, 2 when the file does not parse. `/lazy-core.setup`, `lazy-core.autosetup` and `/lazy-core.audit` D20 report what it names. One value is printed: when the tracked file records `daemon.git.post_push_hook`, the object also carries `commands`, `{"daemon.git.post_push_hook": <the recorded command>}`, so the operator can set the command in the overlay by hand.
- `settings-ignored --drop` removes those keys from the tracked file of this checkout and prints `{"dropped": [...], "file": ..., "overlay": ..., "note": ...}`, with the same `commands` when it removed `daemon.git.post_push_hook`; it never writes an overlay. Core migration step `006-drop-ignored-local-only-keys` runs it once per checkout, superseding steps 001 and 004, which used to move the values. A removed value stays in the git history of the file only when it was committed.

**A routine never writes these files.** The daemon marks every process it starts for a routine with `LAZYCORTEX_ROUTINE_PROCESS`, and its children inherit the mark; only a live session started for a test gets a clean environment, with a sandbox of its own. In a marked process the core CLI refuses to write, move or copy over a file that grants rights: the local overlay and `.claude/settings.local.json` of any checkout, the settings files in the user's Claude config directory, and the sandbox file `.runtime/sandbox.settings.json`. It also refuses `sandbox-sync` with an extra grant. A command that a plugin declared comes from the tracked file, so without this a job could use one to set the overlay. The expert pump keeps the writes a job needs: rebuilding the sandbox file from its own sources, turning plugin auto-update off, stripping the `additionalDirectories` entries macOS asks consent for, and copying the two local settings files into a fresh job worktree. Turning auto-update off also copies a marketplace that the tracked `.claude/settings.json` declares and the local file does not name. The local entry wins over the tracked one, so each copy is recorded in the overlay under `autoupdate_lock.marketplaces`: it is renewed when the tracked entry changes and removed when that goes, and an entry that differs from the record is the operator's and stays. In a checkout locked before there was a record, an entry equal to the tracked one counts as a copy.

**A section read from the machine-wide file alone.** `provider_accounts` in `~/.claude/lazy.settings.json` holds the accounts API providers spend under, see **The `provider_accounts` section** below. A section of that name in a project's files is not read.

**Which sections are versioned.** Only the keys listed in `CURRENT_VERSIONS` (`bin/lazy_settings.py`) — `migrate_all` iterates that constant and nothing else, so a key absent from it is never stamped with an `_version` on disk and can never acquire a migration ladder. `load_section` itself is indifferent: it reads and merges any top-level key it is handed, versioned or not. Five live sections are read that way without appearing in the constant:

| Key | Read by | Shape |
|---|---|---|
| `providers` | `provider_env.resolve_provider` | `{<name>: {base_url, token_env, models, billing, account, codex_home}}`, read only from the local overlay — see `lazy-core.expert-runtime-schema` § Providers |
| `hooks` | `hook_gate` | `{disabled: [<hook short name>, ...]}` — see `lazy-core.expert-runtime-schema` § Lazycortex hooks |
| `models` | `model_limits.validate`, `model_limits.resolve_max_budget_usd` | `{max_budget_usd, providers: {<name>: {max_budget_usd, tiers: {<tier>: {max_budget_usd}}}}}` — see **The `models` section** below |
| `sandbox` | `sandbox_scope.load_declared` | Claude Code's own `sandbox` object (`network.allowedDomains` above all), laid over the expert-spawn sandbox file; read only from the local overlay — see `lazy-core.expert-runtime-schema` § Sandbox |
| `live_session` | `live_session_access.SessionAccess.load` | `{enabled, plugins, network, filesystem, key_env, repo_mark}`, read only from the local overlay — see `lazy-core.expert-runtime-schema` § Live sessions |

**The `agent` field of an expert.** `experts.<expert>.agent` names the agent the expert's jobs run, in one of three forms that `expert_pump.parse_agent_plugin` and `reference_resolver` read:

- `<plugin>:<name>`: an agent the plugin ships; the job keeps that plugin loaded.
- `user:<name>`: an agent under `~/.claude/agents/`.
- A bare `<name>`: an agent under the repository's own `.claude/agents/`.

`/lazy-core.install` writes the form of the scope it found the agent in.

**The `provider` field of an expert.** `experts.<expert>.provider` is read through `provider_env.resolve_expert_provider` only:

- Job queued by a routine that sets `provider` or `model`: the routine's value goes before the expert's (`lazy-core.routine-types-schema`).
- Field absent or empty: the expert runs on the Claude subscription.
- `"claude"`: the expert runs on the Claude subscription; the name is reserved, so no `providers` entry can carry it, and a local-file value of `claude` overrides a tracked provider name.
- Any other name: the expert runs on that `providers` entry, and its `model`, when set, is one of the four tier aliases.
- Expert on the Claude subscription: `model` may be a full model name.

**The `provider_accounts` section.** One record per account of an API provider, kept once per machine in `~/.claude/lazy.settings.json`, so the projects that spend under one account share its limit and prices:

```json
{
  "provider_accounts": {
    "<account>": {
      "weekly_limit_usd": 50,
      "week_resets_at": "2026-01-05T00:00:00+03:00",
      "prices_usd_per_mtok": {
        "<model>": { "input": 1.0, "cache_read": 0.1, "cache_write": 1.0, "output": 4.0 }
      }
    }
  }
}
```

- `<account>`: letters, digits, `.`, `_` and `-`, a letter or a digit first. `providers.<name>.account` names it.
- `weekly_limit_usd`: dollars per week, above 0. It needs `week_resets_at` and a price for each of the provider's four models. Absent: the account only counts its spend.
- `week_resets_at`: any one moment the week resets, ISO 8601 with an offset. Weeks of seven days are counted from it both ways.
- `prices_usd_per_mtok`: dollars per million tokens, keyed by the model name as the provider's `models` writes it. A model carries all four prices.
- No key has a default. An unknown key is refused; keys starting with `_` are ignored.
- Written by `/lazy-core.providers`, with numbers the operator gives.

**Verbs of providers and accounts.** Each takes the form of § 1:

- `provider-validate <name> --entry <json>` and `provider-account-validate <name> --entry <json>`: print a JSON list of errors and write nothing; `[]` and exit 0 when the entry is valid, exit 1 otherwise. The second judges the account alone, not whether it prices a provider's models.
- `provider-usage [--cwd <repo-root>]`: prints one row per provider, `claude` first: `provider`, `billing`, `account`, `unlimited` (an API with no weekly limit), `spent_percent` (percent by window name, empty while unknown), `held_until` (epoch seconds, or null when no job waits) and `error` (why the provider, its account or its boundary cannot be used, or null). Exits 1 when a row carries an error. It reads what is on record and asks no provider.
- `settings-provider-spend [--check] [--cwd <repo-root>]`: replaces the retired `warning_utilization_threshold` with `stop_at_percent.claude` in both settings files and writes `billing: "api"` on each overlay provider that names no kind. Prints `{"changes": {...}, "dropped": {...}}` by file. `--check` writes nothing and exits 1 when there is nothing to change; an unreadable file exits 2.

**The `models` section.** Per-session spend limits, one number per session (`claude -p --max-budget-usd`):

```json
{
  "models": {
    "max_budget_usd": 27,
    "providers": {
      "claude": { "tiers": { "opus": { "max_budget_usd": 30 } } },
      "kimi-rt": { "max_budget_usd": 20 }
    }
  },
  "experts": { "software.editor": { "max_budget_usd": 15 } }
}
```

- Unit: dollars, as Claude Code estimates them; tokens of a third-party provider's model are counted at Claude prices. An account's weekly limit is counted apart, at the account's own prices.
- Order of the pick, first level that names a number wins: `experts.<expert>.max_budget_usd`, then `models.providers.<provider>.tiers.<tier>.max_budget_usd`, then `models.providers.<provider>.max_budget_usd`, then `models.max_budget_usd`.
- Tier level: applies only when the session's `model` is one of the four tier aliases; a full model name skips it.
- Provider name: the one the job runs on, `claude` when neither the routine nor the expert names one.
- No key at any level: the session has no limit.
- `claude`: reserved; may appear in `models.providers` with no `providers` record. Any other name in `models.providers` must exist in the `providers` section.
- Valid value: a positive finite number; a string, `0`, a negative number, a bool, `null` and a list are refused.
- Install seed: `models.max_budget_usd` and `experts.<expert>.max_budget_usd` may be `{"value": N, "seeded_from": N}`; the limit is `value`; `value` and `seeded_from` are each checked like a bare number, an error naming `<path>.seeded_from` for the latter. An object with other keys, or a seed at a provider or tier level, is refused.
- Seeded by install: `/lazy-core.install` seeds `models.max_budget_usd` = 27; `/lazy-experts.install` seeds `max_budget_usd` = 57 on every expert whose role is `developer`. Both go through `seed-value`: an absent key gets the seed, an untouched seed (`value` equal to `seeded_from`) follows the shipped default, a bare number or an edited seed is never touched.
- Session stopped at its limit: retried while `daemon.budget_max_retries` lasts (absent: 0), then the job fails as a logical error; the runtime never halts for it.
- Unknown key, or a tier outside `fable`, `opus`, `sonnet`, `haiku`: refused. Keys starting with `_` are ignored.
- Refusal: `dispatch_job` raises `ModelLimitsConfigError` before any job bundle is written.

**The `timeout_sec` field of an expert.** The time limit of one session of the expert, in seconds, read through `expert_runtime.resolve_session_timeout_sec`:

```json
{
  "routines": { "lazy-expert.pump": { "timeout_sec": 1800 } },
  "experts": { "software.developer": { "timeout_sec": 7200 } }
}
```

- `experts.<expert>.timeout_sec` set: the session's limit.
- Field absent: the limit is `routines["lazy-expert.pump"].timeout_sec`; with that absent too, the routine default of 300.
- Counting: the limit runs from the moment the pump takes the job, so the work before the spawn (stopping a leftover session, the base merge, the worktree bootstrap) counts against it.
- Session still running at its limit: the pump kills it and keeps its transcript; a job on a job branch keeps the session's uncommitted work as `worktree-leftover-<n>.patch` in its bundle. The job stays queued with a transient error while `daemon.time_limit_max_retries` lasts (absent: 1), then fails as a logical error; these stops never spend `daemon.transient_max_retries`.
- Pump routine run: the daemon waits for the longest limit plus 60 s; the pump routine's own `timeout_sec` counts as one of those limits.
- Valid value: a positive integer; a string, `0`, a negative number, a bool, a fraction and `null` are refused.
- Install seed: `{"value": N, "seeded_from": N}` counts as `value`; `value` and `seeded_from` are each checked like a bare integer; `/lazy-experts.install` seeds 7200 on every expert whose role is `developer` and 3600 on every expert whose role is `tester`.
- Refusal at dispatch: `dispatch_job` raises `SessionTimeoutConfigError` naming the expert before any job bundle is written.
- Refusal at claim: the pump closes the job as a logical error before anything is spawned.
- Malformed value in the daemon's wait for the pump routine: left out of the longest limit and named in one stderr line.

**Retired sections.** A section no plugin reads any more is listed in `RETIRED_SECTIONS` (`bin/lazy_settings.py`) instead: `migrate_all` deletes it from the file whatever its `_version` or content, and never stamps it back. `repos` is retired — a product's code always lives in the repository that holds its spec catalog.

A third root key is not a section at all: `language` is a bare string (`"language": "ru"`), read straight off the parsed JSON document by consumer plugins and never through `load_section`. The `_version` invariant does not reach it.

**Language keys.** Every language value anywhere in the settings — and in a spec document's own frontmatter — is an ISO 639-1 code (`ru`, `en`). Free-form names are not accepted; `lazy-core.doctor` flags one and offers the rewrite.

| Key | Where | Read by | Written by |
|---|---|---|---|
| `language` | root of `lazy.settings.json` | all three chains' resolvers, as the shared fallback | the operator; no wizard writes it |
| `spec.language` | `spec` section | `lazycortex-specs`' `resolve-language` | `/lazy-spec.install` Step 4 |
| `products[<key>].language` | `products` section, per product | `lazycortex-specs`' `resolve-language` | `/lazy-spec.product-config` |
| `spec_language` | a spec document's own frontmatter | `lazycortex-specs`' `resolve-language` | the document's author |
| `wiki.language` | `wiki` section | `lazycortex-wiki`'s `resolve-language` | `/lazy-wiki.configure vault` |
| `wiki.domains.language` | `wiki.domains` section | the domain index caption and the domain-spec writer payload | `/lazy-wiki.configure domains` |

Each chain resolves first non-empty wins, ending at the floor `en`: specs walks document frontmatter → product → `spec` section → root → `en`; wiki walks `wiki.language` → root → `en`; core reads root → `en`. The section → root → `en` part belongs to core's `resolve-language`: called with `--section <name>` it reads `<name>.language`, then the root `language`, then `en`; without the flag it reads the root and the floor only. `wiki.domains.language` is not part of a chain — the generated domain docs may be authored in a language of their own, so the key stands alone with `en` as its floor.

`review.language` was read by `lazycortex-review` and written by nothing; it is **no longer read** anywhere. Review works in the language of the document it reviews, and takes its own fixed operator-facing strings from the root `language`. A leftover key in a settings file is inert.

---

## 3. Migration ladder filesystem layout

Migrations live at:

```
bin/lazy_settings_migrations/<section_module>.py
```

Section key → module name translation: dots and hyphens become underscores.

| Section key | Module name |
|---|---|
| `daemon` | `daemon` |
| `agent_models` | `agent_models` |
| `my-plugin.state` | `my_plugin_state` |

Each module exports a single dict:

```python
# bin/lazy_settings_migrations/daemon.py
MIGRATIONS = {}  # {from_version: callable}
```

When a migration exists, the callable receives the current section dict and returns the updated dict. The helper increments `_version` after each step and writes back atomically. If no migrations are needed yet, `MIGRATIONS = {}` is the correct empty declaration.

**Local-overlay sections without a stamp.** A section of `lazy.settings.local.json` without its own `_version` takes the version of the tracked file's same section. A tracked section that is a bare `{"_version": N}` stub with no other key — `migrate_all` itself writes one for every section the file lacked — gives no version to the overlay and counts as not carried. When the tracked file does not carry that section, a module may declare two optional tables that let the ladder read the version from the data itself:

- `LEGACY_SHAPES = {N: predicate}` — the section holds a shape (a retired key, name or reference) that only versions up to `N` hold. The oldest shape found sets the version the overlay section is walked from; none found means current.
- `AMBIGUOUS_VALUES = {N: predicate}` — step `N` rewrites a value a current section may legitimately hold too (an old seeded default). When such a step lies below the start version and the section holds the value, the version is unknown: the section is left as stored, and `lazy_settings.py migrate` prints an `unmigrated: <section> …` line asking for a `_version` stamp in the file it names, on every run until the stamp is there.

`daemon`, `wiki`, `routines`, `review` and `experts` declare both. `terms`, `products`, `spec` and `agent_models` need neither: every step of theirs leaves current data unchanged, so such a section is walked from the first step, a bare stub in the tracked file included.

**Tracked sections without a stamp.** A section of `lazy.settings.json` that has content but no `_version` is walked from version 1. `review` is the exception, because its steps seed classes and experts a current section may lack on purpose: its version is read from its own data through the same two tables. No retired shape stamps it current with nothing added; a retired shape walks it from the version found; an unknown version leaves it as stored, unstamped, with an `unmigrated:` line naming the tracked file, and an unstamped overlay `review` section then dates itself from its own data.

The helper discovers migration modules via `importlib.import_module`. A `ModuleNotFoundError` is treated as an empty ladder (no migrations defined), so new plugins do not need a migrations file until they have their first schema change.

---

## 4. Idempotency on read

`load_section` is safe to call repeatedly. It is always a pure read — no migration, no write, no lock, no side effect — whatever version the section or the root carries.

The write-back belongs to `migrate_all` (install / doctor-side, see § 2). It writes the file only when something changed:

- A root `version` field was migrated to per-section `_version`, **or**
- A section's `_version` was below `CURRENT_VERSIONS[section_key]` and a migration step ran, **or**
- An unstamped `review` section was found current and stamped, **or**
- A retired section was deleted.

---

## 5. Atomic write semantics

All writes (both `migrate_all` migration write-back and `save_section`) go through `_atomic_write`:

1. `tempfile.mkstemp(dir=<same directory as target>)` — ensures the temp file is on the same filesystem.
2. Write the full JSON document to the temp file.
3. `os.replace(tmp, target)` — atomic rename on POSIX; concurrent readers see either the old file or the new file, never partial content.
4. On any exception, the temp file is unlinked before re-raising.

The same-directory temp file is critical: `os.replace` is only atomic when source and destination are on the same filesystem. Placing the temp file elsewhere (e.g. `/tmp`) would break this guarantee on systems where home is a separate mount.
