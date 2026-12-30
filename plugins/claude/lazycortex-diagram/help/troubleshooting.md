---
chapter_type: troubleshooting
summary: "Common failure modes across lazycortex-diagram skills — symptoms, likely causes, and fixes."
last_regen: 2026-12-30
no_diagram: true
source_skills:
  - lazy-diagram.draw
  - lazy-diagram.fix
  - lazy-diagram.install
source_sha: 88d47d0ab4a4435e3073f0c0cd294cb8c976cd21
surface_sha: 8262d7ba684c884a617a56a09533fd962954472d322661764cc8f514950d7bcc
code_sha: none
---
# Troubleshooting

## Plugin not found when running /lazy-diagram.install

**Symptom**: `/lazy-diagram.install` aborts immediately with "plugin not installed" and no further steps execute.

**Likely cause**: `lazycortex-diagram@lazycortex` has no entry in `~/.claude/plugins/installed_plugins.json` — the plugin was never installed on this machine, or the entry was removed. Enabling it in settings does not create that entry.

**Fix**: Add `"lazycortex-diagram@lazycortex": true` to the `enabledPlugins` block in your `settings.json`, then run `/plugin install lazycortex/lazycortex-diagram`. Restart Claude Code and re-run `/lazy-diagram.install`.

---

## /lazy-diagram.install aborts with "plugin cache is empty"

**Symptom**: `/lazy-diagram.install` detects the plugin but then aborts saying the plugin cache is empty and zero rule files were found.

**Likely cause**: The plugin is enabled but its file cache was never populated — either the initial download failed, or the cache was cleared.

**Fix**: Run `/plugin update lazycortex-diagram@lazycortex` to refresh the cache, then re-run `/lazy-diagram.install`.

---

## /lazy-diagram.draw aborts: target file not found

**Symptom**: `/lazy-diagram.draw` fails at Step 1 with `[FAIL] target_file not found`.

**Likely cause**: The path supplied as `target_file` does not exist on disk — it may be a typo, a relative path, or a file not yet created.

**Fix**: Verify the absolute path is correct. If the file does not exist yet, create it first, then re-run `/lazy-diagram.draw` with the correct `target_file=<abs path>`.

---

## /lazy-diagram.draw aborts: anchor heading not found

**Symptom**: `/lazy-diagram.draw` fails at Step 7, after the diagram has already been drawn, with `[FAIL] anchor not found in target_file`. Nothing is written to the file.

**Likely cause**: The heading text passed as `anchor_section` does not appear verbatim as a heading in the target file — casing, extra spaces, or a missing `#` prefix are common causes. Any heading level is accepted.

**Fix**: Open the target file and confirm the exact heading text, including its `#` prefix. Pass the heading to `anchor_section=` exactly as it appears, then re-run.

---

## /lazy-diagram.draw aborts: empty request

**Symptom**: `/lazy-diagram.draw` fails at Step 1 with `[FAIL] empty request`.

**Likely cause**: The `request` parameter was omitted or passed as an empty string.

**Fix**: Supply a non-empty `request=<one-line description>` that describes what the diagram should depict, then re-run.

---

## /lazy-diagram.draw aborts: unsupported format

**Symptom**: `/lazy-diagram.draw` fails at Step 1 with `[FAIL] unsupported format=<value>`.

**Likely cause**: The `format` parameter was pinned to a value other than `mermaid` or `ascii`.

**Fix**: Correct `format=` to either `mermaid` or `ascii`, or omit it and let the skill choose automatically.

---

## Skill cannot match the request to any diagram kind

**Symptom**: `/lazy-diagram.draw` reports `failed:no-kind-fits-request` at Step 3 and stops without producing a diagram.

**Likely cause**: No row in the kind-selection heuristic matched the request phrasing. Requests that are too abstract ("show how it works"), too brief (one word), or that describe a concept the heuristic does not cover will produce this outcome.

**Fix**: Rephrase the request to name actors, entities, states, or decision points explicitly (e.g. "sequence diagram showing how the CI pipeline calls the deploy service"). Alternatively, pin `kind=<kind>` from the available list and re-run.

---

## Scheme file not found

**Symptom**: `/lazy-diagram.draw` or `/lazy-diagram.fix` aborts with `failed:scheme-not-found:<name>` at the scheme-resolution step.

**Likely cause**: A `scheme=<name>` was pinned but no matching `styles-<name>.json` file exists in the plugin templates.

**Fix**: Omit `scheme=` to fall back to the `default` scheme, or verify the scheme name by checking the style files available under `${CLAUDE_PLUGIN_ROOT}/templates/diagram.mermaid/`. Re-run with a valid name or without the `scheme=` parameter.

---

## Format not supported for the chosen kind

**Symptom**: `/lazy-diagram.draw` aborts with `failed:format-not-supported-for-kind=<kind>` at Step 5.

**Likely cause**: No template file exists for the `(kind, format)` combination — for example, requesting `format=ascii` for a `sequence` diagram when only a mermaid template ships for that kind.

**Fix**: Check what templates are available under `${CLAUDE_PLUGIN_ROOT}/templates/diagram.<format>/`. Either switch to a supported format (drop or change `format=`) or choose a kind that has a template for the format you need.

---

## Drawer agent returns a failure reason

**Symptom**: `/lazy-diagram.draw` or `/lazy-diagram.fix` reports `failed:<reason>` at the dispatch step — common reasons include `missing-in-style:<role>` or a note that the request was too sparse.

**Likely cause**: The drawer agent encountered a problem rendering the diagram. `missing-in-style:<role>` means the scheme JSON is missing a required colour role; a "too sparse" message means the request or host-section prose did not provide enough named elements for the drawer to produce a valid body.

**Fix**: Check the reason string. For `missing-in-style:<role>`, omit `scheme=` if you pinned one, so the `default` scheme is used. Scheme files are read from the plugin itself and `/lazy-diagram.install` does not sync them; if the `default` scheme fails, run `/plugin update lazycortex-diagram@lazycortex` and retry. For `wrong-kind:<kind>`, run `/lazy-diagram.draw` again with `kind=` set to the kind it names. For a sparse-request failure, add more specific terminology to the `request=` parameter (for draw) or expand the prose in the host section (for fix), then re-run.

---

## Skill splits the section instead of drawing one diagram

**Symptom**: `/lazy-diagram.draw` or `/lazy-diagram.fix` reports `split-into-N`, and the section you pointed at now has new sub-headings, each with its own fence.

**Likely cause**: The request or host-section prose spans multiple logical diagrams. The drawer determined that a single fence would exceed the density bounds for the kind, so the skill split the section itself without asking.

**Fix**: Nothing is required. The new headings sit one level below your anchor heading, your prose was moved into them word for word, and each part got its own diagram; the report lists one line per part with its outcome. An old fence under the anchor is removed, in a draw run as well as in a fix run. If you dislike the split, edit the headings or prose and re-run the skill on the part concerned.

---

## A part reports failed:split-not-converged

**Symptom**: After a split, one part's outcome is `failed:split-not-converged` and that part has no diagram.

**Likely cause**: The drawer judged that the part's prose still exceeds one diagram. Parts are split only once.

**Fix**: Shorten that part's prose, or split it into headings of your own, then run `/lazy-diagram.draw` on the part heading.

---

## Diagram is skipped as below-threshold

**Symptom**: `/lazy-diagram.draw` or `/lazy-diagram.fix` reports `skipped-below-threshold` and writes nothing.

**Likely cause**: The request or host-section prose has fewer elements than the kind's lower bound. For example, a `flow` diagram is skipped only when it has fewer than two decision points and also fewer than four distinct nodes; meeting either count is enough.

**Fix**: Either expand the request or prose to describe more elements that meet the kind's lower bound, or accept that plain prose is the appropriate artifact for this section and omit the diagram call.

---

## /lazy-diagram.fix aborts: no fence under anchor

**Symptom**: `/lazy-diagram.fix` fails at Step 1 with `[FAIL] no fence under anchor`.

**Likely cause**: The anchor section exists in the target file but contains no `` ```mermaid `` or `` ```text `` fence. Fix only operates on pre-existing fences with one of those two tags. It never picks up a bare `` ``` `` fence or one with a custom tag, and pinning `format=` does not help.

**Fix**: If a diagram is already there under a bare or custom-tag fence, change its opening tag to `mermaid` or `text` to match its content, then re-run `/lazy-diagram.fix`. If there is no diagram yet, create it with `/lazy-diagram.draw`.

---

## /lazy-diagram.fix cannot infer the diagram kind

**Symptom**: `/lazy-diagram.fix` fails at Step 2 with `[FAIL] cannot infer kind from fence syntax` and lists candidate kinds.

**Likely cause**: For a mermaid fence, the syntax marker matches multiple kinds — `flow`, `nav`, `tree`, `decision-tree`, `controls-scheme`, or `screen-scheme` all use `flowchart` syntax. For an ASCII (`` ```text ``) fence, the kind is inferred from the body's shape by testing six ordered rules (`fs-tree`, `tree`, `controls-scheme`, `layout`, `decision-tree`, `flow`, most specific first); the fence is ambiguous when its body matches none of the six, or carries features of two families at once — tree characters alongside box connectors, or chrome samples alongside labelled connectors. Either way the skill refuses to guess.

**Fix**: Pin `kind=<one>` from the candidate list shown in the failure message and re-run `/lazy-diagram.fix`.
