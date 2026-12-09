#!/usr/bin/env node
"use strict";

/**
 * Settings helper of the `config-get` verb of the lazycortex-js plugin.
 *
 * Takes one argument, the directory the settings are looked up from, and prints one JSON line on stdout: the
 * settings `jscf` runs on there, as `JscfConfig.load` gives them. A `package.json` that cannot be read or parsed
 * is refused with `{ "error": "<path>: <why>" }` and exit code 1, where the checker would fall back to its defaults.
 */

const nodeFs = require("node:fs");
const path = require("node:path");

const { JscfConfig } = require("./config.cjs");


// Exit code of a run that printed the settings.
const EXIT_OK = 0;

// Exit code of a run that refused because the settings file could not be read.
const EXIT_FAILED = 1;


/**
 * Tell why the package file that applies to a directory cannot be read, if it cannot.
 *
 * Notes:
 *   - Reads the nearest package file from disk and runs `git` to find the checkout root.
 *
 * @param {string} startDir - Directory the settings are looked up from.
 * @returns {string | null} `<path>: <why>` for a file that cannot be read or parsed, else `null`.
 */
function findReadFailure(startDir) {
  // guard: no package file in reach, nothing to refuse
  const packageDir = JscfConfig.findPackageDir(startDir);
  if (packageDir === null) {
    return null;
  }

  // the file is read and parsed as the checker reads it, only the failure is kept
  const packagePath = path.join(packageDir, JscfConfig.PACKAGE_FILE);
  try {
    JSON.parse(nodeFs.readFileSync(packagePath, JscfConfig.ENCODING));
    return null;
  }
  // a file that cannot be read or is not JSON is reported with its path
  catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    return `${packagePath}: ${reason}`;
  }
}


/**
 * Print the settings of the directory named on the command line.
 *
 * Notes:
 *   - Writes one JSON line to stdout and sets `process.exitCode`.
 */
function main() {
  const startDir = path.resolve(process.argv[2] ?? ".");
  const failure = findReadFailure(startDir);
  if (failure !== null) {
    process.stdout.write(`${JSON.stringify({ error: failure })}\n`);
    process.exitCode = EXIT_FAILED;
    return;
  }
  process.stdout.write(`${JSON.stringify(JscfConfig.load(startDir).values)}\n`);
  process.exitCode = EXIT_OK;
}


main();
