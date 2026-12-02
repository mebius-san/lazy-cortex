# Vendored: acorn

The files in this directory are third-party code, kept byte-identical to the upstream release. They are never edited here: an update replaces them with the files of a newer release and rewrites this record.

| Field | Value |
|---|---|
| Package | `acorn` |
| Version | `8.19.0` |
| Source | `https://registry.npmjs.org/acorn/-/acorn-8.19.0.tgz` |
| Source SHA-1, as the registry records it | `6b26fd97ce1cc9dc50bdf7ad305e9f1384d4f28a` |
| Source SHA-256 | `c6fad21ffa1f2ba20338bf1dde1de911c2093c1aaf7b3af17c477661bd3bfaaf` |
| Taken | 2026-12-01 |
| License | MIT, see `LICENSE` |

## Files

| File | From | SHA-256 |
|---|---|---|
| `acorn.js` | `package/dist/acorn.js` of the source | `b95392d79457d0357555c5ed3e56302d074b92dff119bcf3b44179500b10e9df` |
| `acorn.d.ts` | `package/dist/acorn.d.ts` of the source | `df8107deaf41869871690db7306f87b587e59660d659b1fbb64a7a30cea7cf36` |
| `LICENSE` | `package/LICENSE` of the source | `76a876cf886ff9be2a8b5e2e86514fed06223c8c9f0c1e9ee9606e93841e00b7` |
| `AUTHORS` | `https://raw.githubusercontent.com/acornjs/acorn/8.19.0/AUTHORS` — the source carries none, and `LICENSE` refers to it | `509b2d8f739a34ab8cf91c5f75653af633b421ca8913162ccad5271277e68c38` |

`acorn.d.ts` stands beside `acorn.js` so that a type check of the code that loads the parser reads the declarations and leaves the parser's own source alone.
