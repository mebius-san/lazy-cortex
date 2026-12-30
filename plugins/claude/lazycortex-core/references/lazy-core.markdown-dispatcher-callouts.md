---
description: Markdown shapes of the operator <-> dispatcher channel — callouts, agent callout signatures, question callouts with checkbox options, recommendation markers, command callouts with their mini-plan, history sections, and the coordinator's and review writers' registry rows.
routine_protocol_candidate: true
---
# Markdown: dispatcher callouts

One of the parts of the core markdown protocol (`lazy-core.markdown-dispatcher-callouts`, `lazy-core.markdown-expert-signals`, `lazy-core.markdown-prose`, `lazy-core.markdown-edit-markers` with one file per marker style, and `lazy-core.markdown-registry`). This part owns every shape the operator and the dispatcher exchange: what the dispatcher reads as a gesture and what it writes itself. It says how a block is written, never what it says: what a question asks, which options it offers and what a history line tells belong to the block's author.

## Callouts

Obsidian callouts have a fixed shape:

```
> [!type] Single-line title
> Body line one.
> Body line two if needed.
```

- The first line is ONLY `> [!type] <title>` (optionally followed by a `#tag` cluster). Nothing else on it.
- The title is one line. Never wrap a title across two `>`-prefixed lines — the renderer treats the first `>` line as the title and a wrapped continuation renders inconsistently across viewers.
- The title is a short stub (≤120 chars). The framing prose lives in the body, never in the title.
- Body prose goes on subsequent `>`-prefixed lines, one paragraph per `>`-line.
- Blank line above and below the whole callout block.

Wrong (everything stuffed into the title):

```
> [!question] What drives the choice of defaults — specifically, why are broadcasts off by default while direct messages and mentions are on? The premise establishes... #review/question
```

Wrong (title hard-wrapped across two `>` lines):

```
> [!info] Pick the target. If none is ticked at
> finalize, the request is rejected.
>
> — experts.designer
```

Right:

```
> [!question] What drives the choice of defaults? #review/question
>
> The premise establishes both noise complaints but does not name the primary cost direction. Pick the cost the defaults should avoid:
>
> - [ ] ★ Optimise against miss-cost — broadcasts ON by default.
> - [ ] Optimise against noise-cost — broadcasts OFF by default.
>
> — experts.designer
```

## Agent callout signatures

- **Signed callouts**: every `[!question]`, `[!decision-candidate]`, `[!asset-proposal]`, `[!note]`, `[!info]` and `[!attention]` an agent writes, whatever its tag, carries a signature.
- **Unsigned blocks**: operator blocks — a `[!todo]` command, a `# Coordinator commands` section — the review banner and every other callout type carry none.
- **Shape**: the block ends with a blank quoted line `>`, then `> — <expert name>` as its last quoted line: an em dash (U+2014), one space, the name.
- **The name**: the expert's registry name, the one its job prompt carries on the `- expert name:` line (`experts.designer`, `review.coordinator`). A coordinator signs with its own registry name: `review.coordinator`, `spec.asset-coordinator`, `spec.catalog-coordinator`.
- **Readers**: review's `parse-note` lists every agent callout with its signer (`agent_callouts[].signer`, `null` when unsigned), and the review audit reports an unsigned one as `callout-unsigned` `WARN`. A move about an unsigned callout is left to the review coordinator's model.
- **Spec coordinators' questions**: code compares their signature line verbatim (`note_ops.QUESTION_SIGNATURES`); a ticked block without it wakes no one.

## Question callouts with discrete answers

A question to the operator with a closed answer set lists its answers as `- [ ]` checkbox rows inside the callout body; the operator answers by ticking one.

Structure:

```
> [!question] <short stub> #review/question
>
> <framing prose>
>
> - [ ] <option> — <explanation>
> - [ ] <option> — <explanation>
> - [ ] other — my answer in prose below
>
> — <expert name>
```

- **One option per row**: never pack two options into one row with "and / or".
- **Row shape**: `- [ ] <option> — <explanation>`. What the explanation says is the author's call, set by whoever owns the question (an agent body, a playbook). The escape row and the accept / reject pair of a decision candidate carry no explanation.
- **Options exclude one another**: one tick is the answer. Two or more ticked options answer nothing, and the dispatcher applies none of them (`ticks_contradict` reads it so).
- **The routing question is the one exception**: it offers one `attach` and one change-spawn row per existing asset; one tick per asset is one answer, and two ticks that settle the same asset contradict.
- **No pre-ticks**: the author never ticks a row; every tick is the operator's.
- **A `- [ ]` row is the only answer signal a consumer detects**: a callout with no option row can never be marked answered and blocks silently forever. A question that discrete options would mislead is asked as plain body prose, never as a callout with no `- [ ]` rows.
- **The escape row**: when present, it is the last row and reads `- [ ] other — my answer in prose below`; the operator's prose written under the callout is the answer. A routing question may carry it too.
- **One `other` tick**: the answer is the prose under the callout. `other` ticked beside any other row contradicts, as any two ticks do.
- **Contradicting ticks**: the dispatcher's verb (`question-clear-ticks` in the spec catalog, `clear-multi-ticks` in review) unticks every row and writes one plain quoted line under the last option, in the document's language, from its locale entry `question.multi-ticked` (`> Several options were ticked, so none was applied. Tick one.`). It writes that line once.

### Where a question callout stands

- **Review writer or review coordinator**: `[!question] #review/question` inside the document under review.
- **Spec coordinator** (`spec.asset-coordinator`, `spec.catalog-coordinator`): a `[!question]` with no `#review/*` tag. The coordinator drops it on the note it leads (`lazy-spec.coordination-playbook.md` § 11). Review's code ignores an untagged question, which is what keeps it out of the review loop.
- **Request router** (`pilot.router` of the `lazycortex-pilot` plugin): a `[!question]` with no `#review/*` tag, its routing question, in the `# Routing` section of the request it routes.
- **Signature**: every question callout is signed (§ Agent callout signatures); a spec coordinator's last quoted line is `> — spec.asset-coordinator` or `> — spec.catalog-coordinator`, and the request router's is `> — pilot.router`, exactly.

```
> [!question] Which asset does this request belong to?
>
> <framing prose>
>
> - [ ] ★ `attach specs/p/features/login/login.md` — <explanation>
> - [ ] `spawn change sso targets=features/login` — <explanation>
>
> — pilot.router
```

## Recommendation markers (`★`)

- **Where**: in a question whose options the author made up, the author marks its recommendation with `★` (Unicode black star, U+2605) right after the `- [ ]` checkbox.

  ```
  > - [ ] Option without recommendation
  > - [ ] ★ Recommended option
  ```

- **What it means**: the author's vote, never a pre-approval — the operator's tick is the only signal that counts.
- **How many**: exactly one `★` on an ordinary question; on the routing question one `★` at most per asset.
- **Lists of fixed rows carry none**: the accept / reject pair of a decision candidate, the rows of a `[!gate]`, the gestures of a review banner and every other set whose rows a playbook fixes carry no `★`.
- **A `★` row is read like any other**: the routing question's `★ attach …` row is the same `attach` row (the reader strips the mark before it reads the target).
- **Not a tick-list, no star**: plain bullets and prose enumeration never use `★`.

## Checkbox rows are operator-facing only

A `- [ ]` row is an ask addressed to the operator, and the vault indexes every checkbox row as a task, so a decorative one surfaces in the operator's task queries beside the real asks. It is legal in these places only, each read by code:

- inside a question callout (§ Question callouts with discrete answers);
- inside a decision-candidate callout, as its accept / reject pair (`lazy-core.markdown-expert-signals`);
- inside the `[!asset-proposal]` of a red test run's defect, as its choice lines, three under `create` and two under `link` / `reopen` (`lazy-core.markdown-expert-signals`);
- in the rows of a `[!gate]` launch-checkbox callout (`lazy-core.markdown-registry` § Specs);
- in the gestures of a review banner (`lazy-core.markdown-registry` § Review — dispatcher banners);
- inside a conflict callout `[!warning] Conflict with …` of a catalog note's `# Gates` (`lazy-core.markdown-registry` § Specs);
- as a send-back item, `- [ ] <problem> #review/send-back` (§ Callout and tag registry rows);
- in an operator-facing tick-list under its own heading, the request's `# Routing` section among them.

Everywhere else — enumerating alternatives in prose, listing steps, sketching what could be done — plain bullets.

## Command callouts

A `[!todo]` callout with a non-empty body is the free-text channel into the review loop, the reverse direction of a question callout. Wire form:

```
> [!todo] <short imperative, or blank>
> free-text instruction to the coordinator
```

- **Known by its type**: the `[!todo]` type alone marks a command; no tag is written, and a `#review/command` tag left on an older command changes nothing.
- **Never signed**: the block is the operator's, even when the spec coordinator writes it.

- **Not a checkbox**: `- [ ]` is reserved for an ask-the-operator gesture, and this callout is the opposite direction.
- **The mini-plan**: a command the coordinator unfolds becomes a numbered mini-plan written into the **same callout**, below the instruction:

  ```
  > [!todo] <short imperative, or blank>
  > free-text instruction to the coordinator
  >
  > 1. ✓ <step already done>
  > 2. → <step in progress>
  > 3. · <step not started>
  ```

- **Progress marks**: a prefix at the start of each numbered line — `✓` done, `→` in progress, `·` not started; Unicode symbols, never markdown checkboxes (those read as gestures, not progress).
- **A chain that stopped on a failure**: the block is locked with an outcome line naming where it stopped, `reached step N, failed at <what failed>`.
- **A finished or locked command**: one line lands in the journal through `history-append` (§ History sections) and the whole callout is removed, leaving the channel empty for the next command.
- **A catalog note** (spec asset, level note): the command is the body of its own `# Coordinator commands` section, tagged `#protected/spec/coordinator-commands`, never a callout; the mini-plan and its marks go into that section, and a finished command leaves it empty the same way.

When a command is unfolded and how each step runs belong to the commands playbooks (`lazy-review.commands-playbook.md`, `lazy-spec.commands-playbook.md`).

## History sections

A `# History` H1 is a journal for the operator, and the same shape serves every plugin that keeps one — the catalog's status and level notes (`#protected/spec/history`) and a document in review and after it (`#protected/review/log` while the review runs, under the heading `# Review log`; `#protected/review/history` for what it turned down). What a line says belongs to the plugin that keeps the journal.

```
# History
#protected/spec/history
<!-- What has already happened. Filled in automatically. -->

#### 2026-09-07
- operator command "move section X higher" completed

#### 2026-09-12
- asset halted: the `Write code-plan` job failed, see the `[!failure]` under Gates
```

- **First lines**: the ownership tag, then the HTML-comment explainer.
- **Day groups**: a level-4 heading per day, oldest day first, newest last, one blank line before each day heading.
- **A line**: one bullet, with no time and no author.
- **One writer**: every line lands through the core verb `history-append` (file mode, or the JSON-in/JSON-out mode for a writer assembling a note in memory); a plugin's own verbs and coordinators hand it the text and never place a line by hand. The verb opens the day group when the last one is another day.
- **A day heading is content, not a section boundary**: sections are bounded by H1 only.
- **Moments the automation compares**: in frontmatter (`spec_approved_at`, `spec_<gate>_at`), never in a history line.

## Callout and tag registry rows

The rows of the roles this part draws; every other role is in `lazy-core.markdown-registry`, which explains the columns.

### Review — author-written

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| Operator question with answer options | `[!question] #review/question` | expert, or the review coordinator | at least one `- [ ]` option row; the author's signature |
| Operator command | `[!todo]`, no tag | operator, or the spec coordinator | instruction in the body; the mini-plan below it while the command runs; no signature |
| Send-back item | task line `- [ ] <problem> #review/send-back` in the body, outside any fence and callout | expert producing a report | one line per open problem |
| Non-system commentary | `[!note]`, `[!info]` | expert | the author's signature |
| Discussion block of a report; removed when the report's review closes | H1 section, `#review/discussion` its first non-empty line | main writer of a report class | heading in the document's language, block at the end of the report |

There is no concern callout: a `[!attention]` carrying a `#review/concern` tag is outside the closed `#review/*` set and fails the review audit.

### Coordinator

| Role | Type + tag | Author | Mandatory elements |
|---|---|---|---|
| Operator question with answer options | `[!question]` with `- [ ]` options, no `#review/*` tag | `spec.asset-coordinator`, `spec.catalog-coordinator`, `pilot.router` | a blank `>` line, then `> — spec.asset-coordinator`, `> — spec.catalog-coordinator` or `> — pilot.router` as the block's last quoted line |
| Notice to the operator | `[!attention]` | coordinator | the target it is about, and a link to it; the coordinator's signature; when it is used is the asset-type playbooks' |
| Status brief | `# Status brief`, `#protected/spec/status-brief` its first content line | coordinator | the explainer line under the tag; the brief below it |
| Operator rules | `# Coordinator rules`, `#protected/spec/coordinator-rules` its first content line | operator | — |
| Operator commands | `# Coordinator commands`, `#protected/spec/coordinator-commands` its first content line | operator; the coordinator writes the mini-plan into it | the mini-plan's progress marks while the command runs |
| Asset summary | `# Summary`, `#protected/spec/summary` its first content line | coordinator | one line under the explainer line |
| Attachment registry | `# Attachments`, `#protected/spec/attachments` its first content line | coordinator | one line per non-markdown attachment: the file's link and its owning document |
| Mini-plan progress marks | `✓` / `→` / `·` prefix on numbered lines | coordinator | never markdown checkboxes |
