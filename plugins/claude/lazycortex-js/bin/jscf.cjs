#!/usr/bin/env node
/**
 * Entry script of `jscf`, the JavaScript code format checker of the lazycortex-js plugin.
 *
 * Checks one file, or every `.js`, `.mjs` and `.cjs` file under a directory, against the format, comment,
 * marker and documentation-block rules of the canon, and prints one `note:` line per finding.
 */

const { JscfCli } = require("./jscf/index.cjs");


process.exitCode = JscfCli.run(process.argv.slice(2), process.cwd());
