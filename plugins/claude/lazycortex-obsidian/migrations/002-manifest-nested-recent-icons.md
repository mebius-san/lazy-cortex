---
since: 8.0.0
supersedes: []
applies_when:
  - {verb: [lazycortex-obsidian, vault-manifest, strip-personal, --check]}
writes:
  - ".obsidian.manifest.json"
---
## Why

Iconize keeps its recently used icons inside the `settings` block of its data (`settings.recentlyUsedIcons`), not at the top level of the payload. The earlier release looked for the key at the top level, so capture kept recording the list, drift reported every change of it, and the strip step left it in every manifest it ran on.

The `vault-manifest strip-personal` verb now finds the list where Iconize keeps it. A manifest the earlier step already passed over still carries the list; until it is stripped, every icon pick on any device shows as manifest drift. The verb removes exactly that key and the bookmarks config entry, and leaves every other key, its value and its order as they are. It never reads or writes `.obsidian/`.

## Steps

`<core-cli>` is the core plugin's `bin/lazycortex-core` file; `<obsidian-cli>` is `bin/lazycortex-obsidian` under the root step 1 prints; `<repo-root>` is the root of the repository being migrated.

1. `"${LAZYCORTEX_PYTHON:-python3}" <core-cli> plugin-root lazycortex-obsidian --cwd "<repo-root>"`
2. `"${LAZYCORTEX_PYTHON:-python3}" <obsidian-cli> vault-manifest strip-personal "<repo-root>"`

## Done when

- `"${LAZYCORTEX_PYTHON:-python3}" <obsidian-cli> vault-manifest strip-personal --check "<repo-root>"` exits 1: the manifest carries neither `config["bookmarks.json"]` nor Iconize's `settings.recentlyUsedIcons` key.
