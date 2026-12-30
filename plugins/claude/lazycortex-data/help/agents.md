---
chapter_type: block
summary: "Three dispatched agents judge data files against the canon and write Domain and Contract knowledge blocks into their comments."
diagram_spec:
  anchor: "How the agents are reached"
  request: "Flow showing chk-data review writing a manifest and naming the code-reviewer agent, which writes a findings JSON that chk-data review --render prints; and the domain-writer and contract-writer agents each reading the canon, writing a block into a YAML, TOML, JSONC or JSON5 file, then verifying with chk-data and the knowledge-blocks reader"
source_skills:
  - lazy-data.code-reviewer
  - lazy-data.domain-writer
  - lazy-data.contract-writer
last_regen: 2026-12-30
source_sha: 6a1cdd31b22edf6a05d34d084bf9fa441609d6cf
surface_sha: fc43b11d353591f29e91b04dd5ba3134194fb902dab0aa9c2ae05d5703472416
code_sha: ede2a29e80f1717b19f33bcba5d36980f4ccbd5734d0aa15811fe983f685d778
---

# Agents

The checker proves the form of a data file: layout, parsing, duplicate keys, the comment canon. Two jobs are left that a checker cannot do. Someone has to judge the rules that depend on meaning, and someone has to write down the knowledge the data alone cannot say. This block is the three agents that do those jobs. Each one reads the canon and your project overlay before it acts, so it never works from memory of the rules.

## What's in this block

**`lazy-data.code-reviewer` judges what no checker can prove.** It is the agent behind the guideline review. When `chk-data review` collects the changed files, it writes a manifest and names this agent. The reviewer reads the manifest, reads every guideline layer in full, and builds its checklist from the canon of that run: the items the checking guidelines list under "What the review judges", plus every sentence the YAML, JSON, TOML and comment guidelines mark as judged in review. It then reads each file of the scope, checks the checklist against it, and writes its findings as JSON for `chk-data review --render` to print. It never edits a file it reviews. The findings document is its only write. You can also dispatch it directly with a list of files: with no manifest it takes the canon from the plugin, finds the other layers itself, and writes the findings under `.runtime/lazy-data/review/`. For a changed file it also reads the diff, so it can tell a touched region from an untouched one, but it judges the current state of the file, not only the diff.

Several rules keep a review repeatable:

- The prompt is read only for the scope. A focus, an extra task, a subset of the files or a list of findings called closed is ignored, so each run judges the current state of the files from scratch.
- A finding that `chk-data all` would already report is dropped, because the phases ran before the review.
- Layers override each other from weakest to strongest: the plugin canon, your overlay under `docs/guidelines/data/`, your rules that scope themselves to data files, then `CLAUDE.md`. A later layer narrows, replaces or switches off an item. It never adds one, and a clause your project overrode is never reported.
- Every finding names a file of the scope, a line number and the checklist item it violates. Values a file holds, such as the text of a message or a number, are outside the canon unless a clause judges them.
- Severity is `FAIL` for a clause the canon states as mandatory or as needing your approval, and for a waiver whose reason does not make the file right as written where the file could be fixed instead; `WARN` for any other violation, `INFO` for what is worth knowing. A severity a clause states for itself wins.

**`lazy-data.domain-writer` records the rules of your product.** A `Domain(<group>):` block describes a rule the data encodes in plain product language: what a setting means for the product, which values it may take, in which order entries apply, under which condition. It answers "what are the rules?", never "how is the file laid out?". The writer walks the whole file before it writes anything and judges each candidate on one question: does the product impose this rule, or is it technique? Indentation, key order, anchors and aliases are technique and are rejected. A generic list such as log levels or port numbers is rejected too, because it could serve a project about anything. A rule that several places share is written once, where the family declares itself, and each place keeps only what is its own.

The group comes from your project's domain-groups dictionary. Name it in the dispatch with `dictionary=<path>`, or let the agent resolve it from the project's wiki domains setting, falling back to `docs/guidelines/domain-groups.md`. The agent never invents a permanent group. When no listed group fits, or the dictionary is missing, it writes the block under `Domain(unfiled):` and reports a candidate group name with a one-line gloss, so you can decide whether the group should exist. The checker reports every parked block on every run, so parking is a temporary state, never a group, and `/lazy-wiki.knowledge-sweep` refiles parked blocks later. A group name is lowercase with at least two dot-separated segments. Parked blocks are refiled later: a dispatch carrying `refile=true` re-picks the group of blocks that are parked, and `rename=<old-group>-><new-group>` applies a group rename you decided. Refile changes the group in the header line and nothing else.

**`lazy-data.contract-writer` records the promises other code builds on.** A `Contract:` block states what a key, a field, a section or a value promises to the code or files that depend on it, so a plausible edit does not silently break them. Before it writes anything the agent searches the project for the other side: the program that reads the key, the schema or loader that validates the field, the other files that must repeat the value. A promise is written only when something builds on it and a realistic edit, such as a rename, a restructure or a moved entry, could break it. Otherwise the agent declines and says why: `declined-unused`, `declined-unbreakable`, or `declined-domain` when the text is really a product rule (the report names the `Domain` destination). The text says what the other side may rely on, never how the file delivers it.

Both writers share the same ground rules:

- They write only into YAML, TOML, JSONC and JSON5, the formats that hold comments. JSON and JSONL hold none, so a rule or promise found there is reported as declined with the reason `no-comments`, never written elsewhere.
- The block takes the comment syntax of the file (`#` in YAML and TOML, `//` or `/* */` in JSONC and JSON5), stands alone with a blank line around it, and sits directly above the entry it covers. The entry below still opens with its own purpose comment. When it has none, the writer reports the gap and writes none, because the purpose comment is the author's.
- Blocks are written in English, whatever language the file's values, your documents or the dispatch prompt use. A dispatch asking for another language gets English, and the report says so.
- They never touch a key, a value, a purpose comment, a waiver or another marker. An existing block is never removed or changed unless the dispatch approves that exact block.
- They verify their own work. Each runs `chk-data all <file> -q` on every changed file and fixes any `marker-clause` finding that names a block it wrote. It then confirms that the plugin's knowledge-blocks reader finds each block at its header with only its own lines and no neighbouring comment. A finding in something that is not the agent's own block is reported, never fixed. The guideline review is not theirs to run; the session that dispatched them owns it.

Every run starts with a step ledger and ends with a report that has one line per step, so a skipped step shows up as a missing line. The domain-writer's report adds one `topic:` line per candidate it considered, written or rejected with the reason, so you see what was weighed and not only what survived.

## How they work together

The reviewer sits on the checking side of the plugin. After a batch of data-file edits, `/lazy-data.check-style` or `chk-data review` produces the manifest, the reviewer judges it, and the findings come back as a `FAIL` / `WARN` / `INFO` list. The reviewer reports and never fixes, so repairs stay with you or with the check-and-clean-up pass.

The two writers sit on the knowledge side, and they split one decision between them: is this fact a rule of the product or a promise to other code? Reach for the domain-writer when the knowledge explains what the data means to users. Reach for the contract-writer when the knowledge is what an edit has to keep intact for something that reads the file. Dispatching the wrong one is safe: the contract-writer declines a product rule and names `Domain` as the destination, and the domain-writer rejects technique.

The blocks they write feed the rest of the plugin. The knowledge-blocks reader ties each block to the entry it describes, which is how the wiki's domain tooling reads your data files without parsing them. The reviewer in turn checks that such blocks follow the canon.

## Where this fits

The reviewer is registered as the expert `data.code-reviewer` by `/lazy-data.install`, and install also seeds the model tiers of all three agents. The comment canon the writers follow is part of the discipline block, and your per-project additions live in the overlay under `docs/guidelines/data/`. Both are read after the canon and override it on conflict.

## How the agents are reached

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  chkDataReview["chk-data review"]
  manifest["Manifest"]
  codeReviewer["code-reviewer agent"]
  findingsJson["Findings JSON"]
  chkDataRender["chk-data review --render"]
  findingsPrinted["Findings printed"]
  domainWriter["domain-writer agent"]
  contractWriter["contract-writer agent"]
  readCanon["Read the canon"]
  writeBlock["Write block into YAML, TOML, JSONC or JSON5 file"]
  verifyChkData["Verify with chk-data"]
  verifyReader["Verify with knowledge-blocks reader"]

  chkDataReview -->|writes| manifest
  manifest -->|names| codeReviewer
  codeReviewer -->|writes| findingsJson
  findingsJson -->|read by| chkDataRender
  chkDataRender -->|prints| findingsPrinted

  domainWriter -->|reads| readCanon
  contractWriter -->|reads| readCanon
  readCanon -->|guides| writeBlock
  writeBlock -->|then run| verifyChkData
  verifyChkData -->|then run| verifyReader

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef service fill:#1e4a5f,stroke:#4abce2,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  class chkDataReview entry
  class domainWriter entry
  class contractWriter entry
  class manifest action
  class findingsJson action
  class chkDataRender action
  class readCanon action
  class writeBlock action
  class verifyChkData action
  class verifyReader action
  class codeReviewer service
  class findingsPrinted success
```
