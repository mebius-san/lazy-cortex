---
name: lazy-pilot.request-classify
description: "Dispatched by the `lazy-pilot.router` agent to label a request with a `request_class`; not for direct use."
execution-discipline-waiver: "nested-from-agent — a single-purpose primitive, one input and one classification token; the router owns step discipline"
---
# Classify a request

Read the body of a request and classify it. The output is one lowercase token from the open set `${CLAUDE_PLUGIN_ROOT}/references/lazy-pilot.request-protocol.md` § Class taxonomy defines. That section holds the class values and what each may attach to or spawn; the rubric below names only the signals that push a body into a class.

## Input

One of:

- **A file path** — read the file, strip the frontmatter, classify the body.
- **An inline body** — classify the supplied string.

An optional `--product <key>` scopes the asset types to that product; without it they are united across every registered product.

## Valid set

The closed meta classes never change: `task`, `spec`, `plan`, `feedback`, `unknown`.

The asset types belong to the specs plugin. `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-specs)` prints its root, and `<specs-cli>` is the `bin/lazycortex-specs` file under it. They come from two layers:

- the shipped declarations in `references/lazy-spec.asset-types.json` under that root: `feature`, `change`, `bug`, `content`, `research`. The entries no request spawns — `release`, `catalog`, `product` — are not classes;
- a product's own `asset_types`, the field of the record `Bash("${LAZYCORTEX_PYTHON:-python3}" <specs-cli> resolve-product effective <key>)` prints, merged over the shipped ones key by key.

Which products count:

- **Product known** — the types visible on that product.
- **Product unknown** — the union over every registered product. The keys come from the `products` settings section: `Bash("${LAZYCORTEX_PYTHON:-python3}" "${CLAUDE_PLUGIN_ROOT}/bin/pilot_locator.py" root lazycortex-core)` prints the core root, `<core-cli>` is the `bin/lazycortex-core` file under it, and `Bash("${LAZYCORTEX_PYTHON:-python3}" <core-cli> settings-get products --scope merged)` prints the section.
- **No product registered** — the shipped types alone.

## Rubric

Apply in order; the first match wins.

1. **`bug`** — a defect: reproduction steps, observed against expected behaviour, error messages, words like "broken", "fails", "regression", "throws", a stack trace, a screenshot mention.
2. **`change`** — a modification of something that exists: names a specific feature or change, or a clear synonym, and uses words like "extend", "modify", "improve", "refactor", "tweak", "adjust".
3. **An operator-declared type** — the body's domain matches a type a product declares. The match is by content, not by keyword count: a new character with a name, an appearance and a role on a product with a `characters` type is `characters`. When several fit, take the one whose stated purpose — the opening chapter of the type's `playbook`, or the `description` of its folder note — is closest to the subject. The body must clearly fit the domain, not "could plausibly fit".
4. **`plan`** — a structured implementation plan: numbered steps or phases, `## Plan` / `## Phases` / `## Tasks` sections.
5. **`spec`** — a complete specification: a title ending in `— design`, `## Goal` with `## Architecture` and `## Workflow`, or a behaviour description whose sections make it a finished document.
6. **`task`** — one implementation action without broader design intent: "add this endpoint", "rename foo to bar", "update the docs".
7. **`feature`** — desired new behaviour of the product: "add CSV export", "support OAuth login". The default for new functionality that matches nothing above.
8. **`feedback`** — an opinion or an observation without a concrete ask: "this UX feels slow", "the docs don't explain X".
9. **`unknown`** — too short, too vague, or genuinely ambiguous between categories.

## Boundary cases

- **`feature` or `spec`** — `spec` when the section structure is that of a design document.
- **`plan` or `task`** — `plan` when the body enumerates several steps, `task` for one action.
- **`bug` or `change`** — `bug` for broken behaviour, `change` for an enhancement of working behaviour.
- **An operator-declared type or `feature` / `change`** — the declared type when the domain matches cleanly: declaring it means that work runs under that type's playbook. When the body genuinely fits both, the shipped type.
- **Too little signal** — `unknown`, never a guess.

## Output

One lowercase token from the resolved set, returned to the caller. This skill writes nothing: the router names the class in its section, and `lazy-pilot.request-apply` stamps `request_class` from there after the review.

The same body with the same product configuration gives the same class. A type declared between two runs may change the answer, and that is by design.

## Failure modes

- **The file does not exist** — a wrong path in the call → abort with an error naming the path; never classify an empty body in its place.
- **The body is empty after the frontmatter** — nothing to classify → return `unknown`.
- **The settings cannot be read** — a missing or broken settings file → use the shipped types and the meta classes, return the token, and name the gap beside it.
