---
name: lazy-pilot.request-find-candidates
description: "Dispatched by the `lazy-pilot.router` agent to find assets a request could attach to; not for direct use."
execution-discipline-waiver: "nested-from-agent — a single-purpose read-only search; the router owns step discipline"
---
# Find candidate assets for a request

Given a request and its class, search the spec catalog for existing assets it could plausibly attach to. The search reads the catalog and writes nothing. What each class may attach to is `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.request-protocol.md` § Class taxonomy; this skill never restates it.

## Input

- **The request** — its path, or the body text without frontmatter.
- **The class** — the token `lazy-pilot.request-classify` returned. `unknown` is refused: clarify the class first.
- **`--product <key>`**, when the body names a product. Without it every registered product is searched.

## Where the products lie

The registry belongs to the specs plugin. `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-specs)` prints its root, and `<specs-cli>` is the `bin/lazycortex-specs` file under it. `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-product effective <key>)` prints a product's record: `spec_path` is the folder to search, relative to the content root, and `asset_types` holds each type's `default_path`.

The keys and the content root come from the settings. `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-core)` prints the core root, and `<core-cli>` is the `bin/lazycortex-core` file under it. `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get products --scope merged)` prints the registry, and `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get spec --scope merged)` the section whose `vault_root` (default `specs`) is the content root.

## Search scope

Globs relative to the content root, `<product>` being the product's `spec_path`:

| Class | Globs |
|---|---|
| `feature`, `spec` | `<product>/<slug>/<slug>.md` |
| `change` | `<product>/changes/<slug>/<slug>.md`, `<product>/changes/{released,cancelled}/<slug>/<slug>.md` |
| `bug` | `<product>/bugs/<slug>/<slug>.md`, `<product>/bugs/{released,cancelled}/<slug>/<slug>.md` |
| `plan` | those of `feature` and of `change` |
| `task`, `feedback` | those of `feature`, of `change` and of `bug` |
| any other asset type (`content`, `research`, operator-declared) | `<product>/<default_path>/<slug>/<slug>.md`, the type's own `default_path`; `"."` is the product root |

- **An asset's folder note carries its folder's name**: `csv-export/csv-export.md`.
- **Keep only notes whose `spec_role` is `status`.** The product-root glob also matches a nested product's level note (`spec_role: product`) and group folders, which are never candidates.
- **`released/` and `cancelled/`** hold finished changes and bugs. Search inside them; neither folder is a candidate itself.

## Ranking

For each candidate:

1. **Term overlap** — the word stems (lowercase, no stopwords, three characters or more) of the request body against those of the candidate's start document: `bug.md` for a bug, `design.md` otherwise. The score is the Jaccard overlap, 0..1.
2. **Title overlap** — the request's title (its H1, else the first non-empty line) against the candidate's folder name and its start document's H1. The same measure.
3. **Source request signal** — `1.0` when the candidate's `## Source requests` already names a request whose term overlap with this one is at least 0.4, else `0.0`.

`score = 0.5 * term_overlap + 0.4 * title_overlap + 0.1 * source_request_signal`.

## Output

The five best candidates with a score of 0.3 or more, best first, as JSON; an empty list when there are none:

```json
[
  {
    "folder_note_path": "products/dashboards/csv-export/csv-export.md",
    "wikilink": "[[products/dashboards/csv-export/csv-export|dashboards feature: csv-export]]",
    "score": 0.72,
    "rationale": "70% term overlap; design.md mentions CSV export and date filters"
  }
]
```

`folder_note_path` is repo-relative, ready for an `attach` or `reference` line. `rationale` is one sentence naming the strongest signal.

## Reading the list

The caller decides; these are the ordinary readings:

- **The best at 0.7 or more, ahead of the second by 0.2 or more** — one clear target. It still goes into the routing question, where the operator picks `attach` or a change; never applied without that tick.
- **Several at 0.5 or more** — ambiguous: each goes into the question.
- **None, and the class may spawn** — a new asset.
- **None, and the class only attaches** (`task`, `feedback`) — a question: which asset, or reject the request.

## Failure modes

- **The class is `unknown`** — the request was not classified → refuse and say that the class comes first.
- **The product is not registered** — `resolve-product` prints a null `record` → refuse with the list of registered keys.
