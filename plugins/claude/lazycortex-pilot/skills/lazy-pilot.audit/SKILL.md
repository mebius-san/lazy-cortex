---
name: lazy-pilot.audit
description: "Run when the operator asks whether the `pilot/` folder, requests or the upstream mirror are in order, when a request is never opened or applied, when a mirrored unit is stuck, or when the lazycortex-pilot setup misbehaves in a way that smells like config. Read-only; each finding names its repair route."
allowed-tools: Read, Glob, Grep, Bash, Agent
---
# lazy-pilot.audit

Audit the operator folder `pilot/` of this project, its requests, its upstream mirror, and the `lazycortex-pilot` plugin's own rules and artifacts. Read-only: it writes nothing and asks nothing. The audit follows `lazy-core.audit-contract.md` of `lazycortex-core`.

## Execution discipline (MANDATORY — read before any action)

This skill has 6 ordered steps. The executor MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Scan rule files`
   - `Step 2 — Cross-artifact check`
   - `Step 3 — Check the operator folder`
   - `Step 4 — Check the requests`
   - `Step 5 — Check the upstream mirror`
   - `Step 6 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it".
3. **Do not reach Step 6 (Report) until the ledger shows every prior task `completed`.**
4. **The Report step is a structural verifier.** Its output MUST contain one outcome line per step.

## Step 1: Scan rule files

- `Glob: ${CLAUDE_PLUGIN_ROOT}/rules/*.md`. For each file, verify frontmatter parses and the body still encodes the invariants the plugin relies on. (No invariants yet → `INFO no rule files shipped`.)

Outcome: per-rule severity line, or `INFO no rule files shipped`.

## Step 2: Cross-artifact check

- `Glob: ${CLAUDE_PLUGIN_ROOT}/skills/*/SKILL.md` and `${CLAUDE_PLUGIN_ROOT}/agents/*.md`. Verify each carries the execution-discipline preamble (or a `execution-discipline-waiver:` frontmatter key) per `lazy-core.skill-writing § 1` and `lazy-core.agent-writing § 4`.

Outcome: per-artifact severity line.

## Step 3: Check the operator folder

Never keep a list of notes here: run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" folder-plan)`. It writes nothing and prints `{finished, create, existing, not_restored}`.

- **`finished: false`** — one `WARN` "the first install is not finished"; the repair is `/lazy-pilot.install`. The `create` entries with `owner: operator` are not named one by one.
- **An entry of `create` with `owner: pilot`** → `WARN`, the note is missing; the repair is `/lazy-pilot.install`.
- **`not_restored`** — the operator deleted these notes: no finding.
- **A non-zero exit** → one `FAIL` with the error text verbatim.

Outcome: `folder:<n> findings`.

## Step 4: Check the requests

Per `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.request-protocol.md`. Never enumerate the folder by hand: run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" list-requests)`. It prints one JSON object: `requests` (the notes to check, both forms, archived ones included), `folders_without_note`, `duplicate_names`. Attachments, and the `history.md` of a request split into parts, are in none of the lists and are never checked.

- **`folders_without_note`** — a folder with no note of its own name inside, so nobody opens it as a request → `WARN`; the repair is naming the note after the folder.
- **`duplicate_names`** — a file and a folder hold one name → `FAIL`; the repair is renaming one of them.
- **Schema**, for each listed request that carries frontmatter: `spec_role: request`; `request_status` one of `draft`, `accepted`, `rejected`; `request_class` one of the closed meta classes, the shipped asset types or a type a registered product declares. A missing key or a value outside the set → `FAIL`; the repair is correcting the key by hand to a value the protocol names. A request with no frontmatter has just been written and waits for the open routine: no finding.
- **Mirror tag** — `tags` holds exactly one `request/<value>`, equal to `request_status` → otherwise `FAIL`; the repair is correcting the tag by hand.
- **Terminal callout** — an `accepted` or `rejected` request carries the status callout above its title, and an `accepted` one links at least one target in it → otherwise `FAIL`; the repair is restoring the callout from the file's git history.

Outcome: `requests:<n> checked, <m> findings`.

## Step 5: Check the upstream mirror

Run `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" upstream-doctor)`. In this form it prints `{configured, findings}` and writes nothing.

- **`configured: false`** — `pilot.upstream` names no source. Outcome `skipped:not-configured`, no finding of any severity: a feature nobody set up has nothing wrong with it.
- **`configured: true`** — every entry of `findings` is a `FAIL`. Each carries `{kind, repo_key, unit_path, detail}`: render `detail` verbatim, with `unit_path` when present, and the repair route of its kind.

| `kind` | What it means | Repair route |
|---|---|---|
| `missing-note` | a unit directory holds `source/` or `processed/` but no note of its own | run `/lazy-pilot.upstream-run` |
| `tag-status-mismatch` | the note's `tags` do not mirror its `spec_upstream_status` | correct the tag by hand |
| `processed-without-snapshot` | the note reads `processed`, but `processed/` is missing or empty | restore `processed/` from git |
| `dangling-request-link` | an `in-review` unit's request link is missing or resolves to nothing | the operator runs the repair form of `upstream-doctor`, below |
| `unknown-action-label` | the note's `# Actions` section holds a checkbox outside the closed set (`Take into work`, `Process update`, `Postpone`) | remove the row by hand |
| `clone-origin-mismatch` | a source's working clone points at another remote than its `url` | correct the `url`, or remove the clone by hand |
| `unconfigured-source`, `unconfigured-mount` | a folder under `pilot/upstream/` has no matching settings entry | add the entry, or remove the folder by hand |

**The repair form** is `"${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-pilot" upstream-doctor --apply`. It returns such a unit to `drifted` when `processed/` exists, else to `new`, and drops the stale link, one commit per unit; a unit it cannot classify stays, with its reason. Name it in the finding and never run it from here.

**Never findings** — a unit that reads `orphaned`, `invalid`, `excluded` or `postponed`, and an `in-review` unit whose request resolves. These are steady states.

Outcome: `upstream:<n> findings` or `skipped:not-configured`.

## Step 6: Report

Render a markdown report: one section per step, each with its outcome line, and one line per finding:

```
[<SEVERITY>] <path-or-artifact> — <what is wrong>; <repair route>
```

Close with `audit: <PASS|WARN|FAIL> (<n> findings)`.

Outcome: `reported`.

## Failure modes

- **`folder-plan` exits with an error** — the project is not a git repository → report Step 3 as one `FAIL` line with the error text verbatim.
- **`list-requests` or `upstream-doctor` exits with an error** — the settings file does not parse, or a plugin it needs is missing → report the step as one `FAIL` line with the error text verbatim, naming `/lazy-pilot.install` as the route.
