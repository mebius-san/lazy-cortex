---
name: lazy-expert.dispatch-job
description: "Run when a task should be handed to a named expert to run in the background instead of blocking the session — long work the operator wants queued and picked up later. Returns a job_id in seconds; the runtime daemon executes the job and `/lazy-expert.collect-job` retrieves the output."
allowed-tools: Read, Bash(python3 *), Bash("${LAZYCORTEX_PYTHON:-python3}" *), Bash(mkdir -p *), Bash(date -u *), Bash(test *), Write, AskUserQuestion, Agent
---
# Expert Dispatch Job

Submit a job to a named expert's queue. The skill validates the payload against the protocol contract, writes the job to `.experts/.jobs/<expert_name>/`, and returns `{job_id, queue_path}` to the caller.

## Execution discipline (MANDATORY — read before any action)

This skill has 4 ordered steps. The executing agent MUST NOT skip, merge, reorder, or silently omit any step. To make dropped steps structurally impossible:

1. **Before calling any other tool**, write out the step ledger — one line per step below, each marked `pending` — no merging, no abbreviation, no renaming. The canonical list (use these titles verbatim):
   - `Step 1 — Validate inputs`
   - `Step 2 — Verify experts directory`
   - `Step 3 — Dispatch job`
   - `Step 4 — Report`
2. **Re-emit the ledger line for each step — `in_progress` on enter, `completed` on exit.** "Completed" means "I executed the step's logic AND produced an outcome word for it". No-ops count only if they emit an explicit outcome (`asserted`, `unchanged`, `skipped-per-user-choice`, …).
3. **Do not reach the Report step until the ledger shows every prior task `completed` or explicitly `skipped` with an outcome.** A still-`pending` task is a bug — stop and execute it first.
4. **The Report step is a structural verifier.** Its output MUST contain one line per task above. A missing line is a bug; do not render the report with gaps.

## Step 1 — Validate inputs

Required inputs from the caller:
- `expert_name` (string) — a key of the `experts` settings section.
- `payload` (dict) — the request body.
- `protocols` (list, optional, default `[]`) — protocol refs for this job. May be empty if the caller knows the expert ships without protocols. An entry is a reference string, delivered to the expert by name, or `{"ref": "<reference>", "embed": true}`, whose text the pump puts into the expert's prompt at claim. See `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.expert-runtime-schema.md` § Input links.
- `source` / `context` (lists of `{"path": "<repo-relative path>"}` objects, optional) — **path manifests**, never file content. An entry may carry a `description` beside `path`; nothing else names the path. They are recorded into the job's `request.json` under the reserved `_inputs` key; nothing is copied, at dispatch or at claim. The expert reads each entry in place, from its working directory, as the file stands when it reads it; `<job_dir>/source/` and `<job_dir>/context/` hold inline content and the output of `command` entries only. The pump checks at claim that every entry is a string, exists and lies inside the work tree; an entry that fails the check fails the job with a `logical` error. A path that a commit removed is the exception: a removed `source` path cancels the job, a removed `context` path is left out and the job runs. An entry may also carry these marks, described in `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.expert-runtime-schema.md` § Input links:
  - `embed: true` — the pump puts the file's text into the expert's prompt at claim. Absent: the prompt names the path.
  - `optional: true` — a path missing at claim is left out and the job runs. Absent: a missing path fails the job, unless a commit removed it.
  - `command: ["<plugin>", ...]` — a computed entry: `path` is `source/<filename>` or `context/<filename>`, and the pump writes the command's output there at claim and embeds it. It carries neither `embed` nor `optional`.
- `source_inline` / `context_inline` (dicts of filename → value, optional) — content that exists in no file, written into the same two buckets at dispatch time. A value is the text itself, or an object `{"text": "<text>", "embed": true}`:
  - Text: the file is written and not listed in `_inputs`; the prompt names only the bucket's directory, and the expert opens the file there by the name the payload gives it.
  - Object with `embed: true`: the file is written the same way and listed in `_inputs` as a link of the job directory, and the pump puts its text into the expert's prompt at claim under the header `source/<filename>` or `context/<filename>`.
  - Any other value, an object without a string `text`, with an `embed` that is not a boolean, or with any other key: refused by `dispatch-job`.
- `result` (list of `{"path": "result/<filename>"}` objects, optional) — each names one file created as an empty placeholder under `<job_dir>/result/` for the expert to fill.
- `can_commit_in_repo` (boolean, optional) — the commit right of this one job, overriding the expert's `can_commit_in_repo` default; `false` makes the pump inject the no-commit clause. Absent, the expert's default applies; a non-boolean is refused by `dispatch-job`.
- `inherit_protocols` (boolean, optional) — whether the job also receives the protocols of the routine or job that dispatches it.
  - Absent or `true`: the job receives the dispatching routine's or job's protocols, then the bundle's `protocols`.
  - `false`: the job receives only the bundle's `protocols`.
  - Non-boolean, `null` included: `dispatch-job` refuses the bundle and queues no job.
- `dedup_key` (string or non-empty list of strings, optional) — the key or keys the job holds against a second dispatch of the same work. See the same reference, § Dedup key.
- `parallel` (object `{"paths": [...], "keys": [...]}`, optional) — allows the job to run beside another one and names what it will change: `paths` are paths and masks from the repository root, `keys` are free names of anything besides files. Absent: an ordinary job. It does not affect the launch yet. Values, conflicts and refusals: the same reference, § Parallel mark.

Pre-flight checks:
1. `expert_name` must be a non-empty string. If absent → abort: "`expert_name` is required."
2. `payload` must be a dict containing all three standard fields: `kind`, `role`, `request`. If any field is missing → abort with: "payload missing required field(s): <list>. See `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.expert-protocols-contract.md` for the protocol contract."
3. Every entry of `source` / `context` / `result` must be a `{"path": "<string>"}` object — the same shape a path entry has in `request.json` and `response.json`. A bare string is refused by `dispatch-job`. A caller holding text that no file carries passes it as `source_inline` / `context_inline` instead — those are written at dispatch, into `source/` / `context/`.

Optional payload field `guidelines`, a list of repo-relative or absolute paths: the files the expert's work must obey. `dispatch-job` cuts them into pieces in the job dir and embeds the list of the pieces into the expert's prompt; see `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.guidelines-contract.md` § 4.

Other optional payload fields: the `source` / `context` / `result` file-list arrays of `{path, description}` entries, which tell the expert what it will find under the job dir, plus protocol-specific extras. They have the same entry shape as the manifests above and a different meaning: a manifest entry names a file in the repository, which the expert reads in place at its repo-relative path from its working directory; a payload entry names where the expert finds inline content inside the job dir (`source/<file>`, `context/<file>`) or where it writes output (`result/<file>`).

Outcome: `validated` or `aborted`.

## Step 2 — Verify experts directory

Check that `.experts/` exists in the current repo:

```
Bash(test -d .experts && echo ok || echo missing)
```

If output is `missing` → abort: "`.experts/` not initialised — run `/lazy-core.install` first."

Outcome: `asserted` or `aborted`.

## Step 3 — Dispatch job

First confirm the expert entry exists:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" settings-get experts --key '<expert_name>')
```

If it prints `null` → abort with outcome `aborted-no-experts-entry` and the message "`<expert_name>` is not registered in `lazy.settings.json[experts]`."

Then run the core `dispatch-job` verb with the job bundle on stdin — `expert`, `payload`, `protocols` (a JSON array, `[]` when empty), plus whichever of the io keys `source` / `context` / `source_inline` / `context_inline` / `result` and the `can_commit_in_repo`, `inherit_protocols`, `dedup_key` and `parallel` fields the caller passed:

```
Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core" dispatch-job <<'EOF'
{"expert": "<expert_name>", "payload": <payload-json>, "protocols": <protocols-json>, "source": [...], "context": [...], "source_inline": {...}, "context_inline": {...}, "result": [...]}
EOF
)
```

Capture and parse the JSON output: `{job_id, queue_path}` on a fresh dispatch, with `warnings` beside them when a guideline file could not be cut into pieces, `{job_id, status: "already-queued"}` on a dedup hit, `{"error": "…"}` with exit 1 on a bundle parse or dispatch failure.

`dispatch-job` writes `<jdir>/config.json` itself — agent ref, aspects, arguments, git_author — and `<jdir>/request.json`: the payload plus the `_inputs` list of the job's protocols and `source` / `context` entries, which the pump checks and delivers at claim. It touches `READY` last. Do not write either file a second time from here: a later write lands after the primitive's own and drops the `_inputs` list, and the pump then refuses the job. Aspects, arguments, and git_author are taken by the primitive from the expert's own `experts` settings entry; the caller passes none of them. Protocols are the dispatching routine's own plus whatever the caller passed, or only the caller's when `inherit_protocols` is `false`.

Outcome: `dispatched`, `aborted-no-experts-entry` (when the expert has no `experts` settings entry), or `error`. Before dispatching, the skill must verify the expert entry exists; if `settings-get` prints `null`, abort with `aborted-no-experts-entry` and the message "`<expert_name>` is not registered in `lazy.settings.json[experts]`."

## Step 4 — Report

One line per task in the canonical list, with its outcome word. A missing line is a bug.

Print to the caller:

```
job_id:     <job_id>
queue_path: <queue_path>
```

Answer with `warnings`: print each line after these two. The job is queued, and the expert reads the named file whole.

## Failure modes

- **"payload missing required field(s): kind"** (or `role`, `request`) — payload does not conform to the protocol contract → add the missing fields; see `${CLAUDE_PLUGIN_ROOT}/references/lazy-core.expert-protocols-contract.md`.
- **"`.experts/` not initialised"** — the experts directory has not been bootstrapped in this repo → run `/lazy-core.install` to create the required directory layout.
- **Python `FileNotFoundError` or `ModuleNotFoundError`** — `${CLAUDE_PLUGIN_ROOT}/bin/lazycortex-core` is absent or its sibling modules are missing → verify the plugin is installed (`/lazy-core.install`) and `${CLAUDE_PLUGIN_ROOT}` resolves correctly.
- **"`<expert_name>` is not registered in `lazy.settings.json[experts]`"** — the expert was never added or the name is a typo → register via `/lazy-core.install` expert wizard, or correct the name and re-run.
- **`{"error": "bundle parse: …"}`** — the stdin bundle is not one JSON object: `protocols` given as something other than a JSON array, an io key as something other than a JSON list / object → write `[]` / `{}` for the empty cases, or a JSON literal like `["plug:proto"]` / `{"source": [{"path": "docs/spec.md"}]}`.
- **`{"error": "… entries must be {\"path\": \"<string>\"} objects …"}`** — a `source` / `context` / `result` entry is a bare string or an object without a string `path` → write each entry as `{"path": "<repo-relative path>"}`, and each `result` entry as `{"path": "result/<filename>"}`.
- **`{"error": "… parallel …"}`** — `parallel` is not an object, has a key besides `paths` and `keys`, holds an element that is not a non-empty string, or names an absolute path or one outside the repository → name files by their path from the root, and anything outside the repository in `keys`.
- **Job fails with `logical` — "declared path … does not exist at claim time"** — a `source` / `context` entry disappeared between dispatch and the pump's claim check with no commit that removed it → re-dispatch with the path the file lives at now, or pass the content as `source_inline` / `context_inline` when no file holds it.
