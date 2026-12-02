#!/usr/bin/env node
/**
 * Entry script of `jscf`, the JavaScript code format checker of the lazycortex-js plugin.
 *
 * Checks one file, or every `.js`, `.mjs` and `.cjs` file under a directory, against the format, comment,
 * marker and documentation-block rules of the canon. Prints one line per finding,
 * `<path>:<line>: note: [<check>] <message>`, and a summary line that counts the findings and the checked files.
 */

const { JscfCli } = require("./jscf/index.cjs");


process.exitCode = JscfCli.run(process.argv.slice(2), process.cwd());
