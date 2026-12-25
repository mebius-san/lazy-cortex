---
description: Failures of a routine, a daemon, or the agents and skills a routine runs reach the lazycortex-core error ledger and nothing else — signal failure, report in-band failures through the core CLI, keep causes stable, and build no failure channel of your own. Loads when editing agents, skills, commands, or the routine registry.
paths:
  - ".claude/agents/**"
  - ".claude/skills/**"
  - ".claude/commands/**"
  - ".claude/lazy.settings.json"
---
# Error ledger

The lazycortex-core error ledger is the one place a failure of the autonomous runtime is recorded; `error-list`, the metrics and the alerts all read it. This rule applies to every routine registered in `.claude/lazy.settings.json`, to every daemon a project runs beside the runtime, and to every agent, skill and command a routine runs.

`<core-cli>` stands for the core plugin's `bin/lazycortex-core` file — the copy under `~/.claude/plugins/cache/lazycortex/lazycortex-core/<version>/` that `~/.claude/plugins/installed_plugins.json` records as installed, or `plugins/claude/lazycortex-core/` in a checkout that authors the plugin. Every verb runs through the interpreter, `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> <verb>`: the file carries no exec bit and is not on `PATH`.

## 1. A failure is signalled, never described

A routine that failed exits non-zero; the daemon records it as a `routine_error`. An expert job that failed ends with a non-zero exit or a `response.json` whose `outcome` is `error`; the daemon records it as a `job_error`, whether the job ran in a branch of its own or in the shared tree. Every job the metrics count as `failed` is therefore also an incident in the ledger. An agent or skill that describes a failure in its report or a file and then finishes the job as done has hidden it: the ledger never sees it.

## 2. In-band failures go through `error-record`

A failure an exit code cannot express — a skipped item, a partial batch, a step that failed while the rest went through — is reported with the core CLI, from the repository root:

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> error-record --kind plugin_error --cause <stable-id> \
  --incident <key> [--subject <file>] [--severity info|warn|error|crit] [--detail "<one line>"]
```

`--severity` says how soon the operator must act: `crit` for a stopped daemon or a lost job, `error` for work that failed, `warn` for a failure the work went on past, `info` for one the runtime still handles itself. Without it the level follows the kind and the cause, and a `plugin_error` reads as `warn`.

Every reported incident needs a way to close that does not depend on the session that reported it. The answer's `closes` field names what will close this one:

1. `source` — the report came from a run of a `schedule` routine. The routine's next clean run that does not report the key again closes the incident, so the routine reports the failure on every run while it lasts.
2. `subject` — `--subject` named a file of the repository. The incident closes when the file is gone.
3. Neither — only `error-record --incident <key> --resolve` closes it, and the command says so on stderr. The reporting code calls it when the failed step succeeds. A routine that handles one item per run, a `git`, `md-scan` or `inbox` one, and an interval routine always need this call.

## 3. The cause is stable, the detail varies

`--cause` is a short identifier defined once, as a constant in the reporting code. It becomes a metrics label and an alert grouping key, so it never carries an exception text, a path, or any value that changes between failures; those go into `--detail`. `--incident` is a stable key: the same condition always produces the same key, and two conditions never share one.

## 4. Reporting never breaks the work

`error-record` is fire-and-forget. The caller does not branch on its result, and a failed report never aborts the work it reports on.

## 5. The ledger is the only failure channel

No routine, daemon, agent or skill builds a failure mechanism of its own: no private error file, no error sidecar, no stderr line standing in for a report, no alerting of its own. The ledger's metrics and alerts carry every failure from the one place.

## Enforcement

`lazy-core.audit` D19 reads the code a `command` routine runs whenever the repo authors that plugin, installed on the machine or not, and reports as `WARN`, with file and line, a caught error printed or logged before a success exit, a private error file, and an own notification. A plugin the repo does not author is read where it is authored. Agent and skill text stay with a review of the author.
