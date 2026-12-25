---
name: lazy-observe.uninstall
description: "Run when the operator asks to stop shipping metrics from this host, remove the lazycortex-observe service, or clean up before switching to a different observer. DESTRUCTIVE — it unloads the supervised launchd/systemd unit and asks before each deletion."
allowed-tools: Read, Glob, Bash(rm *), Bash(launchctl *), Bash(systemctl *), Bash(test *), Bash(date *), Bash(uname *), Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), AskUserQuestion, Agent
---
# Uninstall lazy-observe

Symmetric undo for `/lazy-observe.install`. Removes the running service, the rendered configs and the plugin's Grafana alert rules. Leaves operator-private answers (URL, auth choice) intact unless the operator opts in to wiping them.

## Execution discipline (MANDATORY — read before any action)

This skill has 7 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Detect host`
   - `Step 2 — Unload service`
   - `Step 3 — Remove rendered configs`
   - `Step 3.5 — Retire Grafana alert rules`
   - `Step 4 — Remove WAL + log directories`
   - `Step 5 — Offer to wipe answer file + token`
   - `Step 6 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** No-ops count only with an explicit outcome word (`removed`, `absent`, `kept-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or `skipped` with an outcome.**
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above.

## Step 1 — Detect host

Same logic as `/lazy-observe.install` Step 1. Map `darwin` → launchd, `linux` → systemd user.

Outcome: `darwin` / `linux` / `unsupported-platform`.

## Step 2 — Unload service

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" unload-service)
```

The command picks the host's service manager itself — `launchctl bootout` of `~/Library/LaunchAgents/com.lazycortex.observe.plist` on darwin (`--plist <path>` overrides it), `systemctl --user disable --now` on linux — and prints `{"ok", "stderr"}`. Both routes tolerate "not loaded" exit codes. Treat "not loaded" as `absent`, not as an error.

Outcome: `unloaded` / `absent`.

## Step 3 — Remove rendered configs

Delete (if present):
- `${XDG_DATA_HOME:-~/.local/share}/lazycortex/observe/agent.river`
- `${XDG_DATA_HOME:-~/.local/share}/lazycortex/observe/agent.yaml`
- `~/Library/LaunchAgents/com.lazycortex.observe.plist` (darwin only)
- `~/.config/systemd/user/lazycortex-observe.service` (linux only)

A target that is already gone is a silent no-op, never an error (idempotent re-run). Use `rm -f`.

Outcome: `removed` (with file count) / `absent`.

## Step 3.5 — Retire Grafana alert rules

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/install.py" remove-alerts)
```

It prints `{"outcome", "dir", "file"}`. Grafana keeps a provisioned rule after its file is deleted and removes it only through a `deleteRules` entry, so the command rewrites the plugin's own `lazycortex-runtime.yaml` into `deleteRules` entries for every rule the plugin ships or shipped before and leaves the file in place. The operator's own rule files are never touched. A later `/lazy-observe.install` overwrites the file with the rules again.

On `removed`, tell the operator that the rules leave Grafana when it restarts.

Outcome: `removed` / `absent` / `skipped-no-grafana`.

## Step 4 — Remove WAL + log directories

This is a destructive deletion, so it KEEPS its confirmation. One question per directory that exists — first the WAL directory at `${XDG_DATA_HOME:-~/.local/share}/lazycortex/observe/wal/`, then the log directory (`~/Library/Logs/lazycortex-observe/` on darwin, `${XDG_STATE_HOME:-~/.local/state}/lazycortex/observe/logs/` on linux) — each filling the block with its own path:

```
Context (print before asking):
- Where: /lazy-observe.uninstall · Step 4 — Remove WAL + log directories; target <dir>
- Found: <dir> present; service <unloaded|absent> (Step 2), rendered configs <removed|absent> (Step 3)
- Why asking: deletion is irreversible — the WAL holds samples not yet shipped to the observer, the log directory the shipper's history
- Answers: `keep` (default) — <dir> stays; reinstalling the same agent picks the WAL up; `delete` — <dir> is removed now and its contents are gone
AskUserQuestion: header "<WAL|Log> directory", question "Keep or delete <dir>?", options `keep` / `delete` with those descriptions.
```

Default `keep` — WAL preserves not-yet-shipped samples, and reinstalling the same agent will pick them up.

An already-absent directory needs no question — state `absent` silently. Ask only when there is something to delete.

Outcome: `removed` / `kept-per-user-choice` / `absent`.

## Step 5 — Offer to wipe answer file + token

This is a destructive deletion of operator-private state, so it KEEPS its confirmation:

```
Context (print before asking):
- Where: /lazy-observe.uninstall · Step 5 — Offer to wipe answer file + token; target ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml and observe.token
- Found: observe.toml <present|absent>, observe.token <present|absent>; service <unloaded|absent> (Step 2), rendered configs <removed|absent> (Step 3)
- Why asking: these files are the only place the remote_write URL and auth choices live; wiping them makes the next install ask everything again
- Answers: `keep` (default) — both files stay; a future /lazy-observe.install reuses them silently; `delete` — both removed now (`rm -f`); the next install asks agent kind, URL, and auth afresh
AskUserQuestion: header "Answer file + token", question "Keep or delete the operator-private observe answers at ${XDG_CONFIG_HOME:-~/.config}/lazycortex/observe.toml and observe.token?", options `keep` / `delete` with those descriptions.
```

Default `keep` — these are the only place URL/auth choices live, and a future install picks them up automatically.

An already-absent answer file / token needs no question — state `absent` silently. If the operator chooses to delete the token file, do it via `rm -f` (the file may already be 0600).

Outcome: `kept-per-user-choice` / `wiped` / `absent`.

## Step 6 — Report

Render a markdown report. One line per Step 1–5, Step 3.5 included, with its outcome word.

Outcome: `reported`.

## Failure modes

- **`launchctl bootout` returns 5 ("Input/output error")** — symptom: bootout fails on macOS after a system update → cause: stale plist label registration → fix: `launchctl remove com.lazycortex.observe`, then rerun.
- **`systemctl --user disable` returns "Unit lazycortex-observe.service does not exist"** — symptom: unit file already gone → cause: prior partial uninstall → fix: `systemctl --user daemon-reload`, then rerun. The skill treats this as `absent`, not an error.
