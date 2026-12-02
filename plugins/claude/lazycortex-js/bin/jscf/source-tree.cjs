const childProcess = require("node:child_process");
const nodeFs = require("node:fs");
const path = require("node:path");

/**
 * @import { ExecFileSyncOptionsWithStringEncoding } from "node:child_process"
 */


// ----------------------------------------------------------------------------------------
/**
 * Lister of the JavaScript source files under a directory.
 *
 * Inside a git checkout the files of a directory are the ones git knows there: tracked ones and untracked ones
 * its ignore rules do not cover. What a project ignores it declares not its own, and is never listed. Outside a
 * checkout every file of the tree is listed.
 */
class SourceTree
{
  // Extensions of the files the checker reads.
  static EXTENSIONS = new Set([ ".js", ".mjs", ".cjs" ]);

  // Path parts that are never scanned, whatever the settings exclude.
  static HARDCODED_EXCLUDES = Object.freeze([ "node_modules" ]);

  // Program asked for the files a checkout knows.
  static GIT = "git";

  // Arguments that make the program print the tracked files and the untracked ones no ignore rule covers, below
  // the directory it runs in, each relative to that directory and ended by a NUL.
  static GIT_KNOWN_ARGS = Object.freeze([ "ls-files", "-z", "--cached", "--others", "--exclude-standard" ]);

  // Character that ends each path in the program's answer.
  static GIT_PATH_END = "\0";

  // Separator of the segments of a path the program prints, on every platform.
  static GIT_SEPARATOR = "/";

  // Most bytes of the program's answer that are read: room for a few million paths.
  static GIT_MAX_BYTES = 512 * 1024 * 1024;

  /**
   * Encoding of every source file.
   *
   * @type {BufferEncoding}
   */
  static ENCODING = "utf8";


  /**
   * Tell whether a path names a file the checker reads.
   *
   * @param {string} filePath - Path to test.
   * @returns {boolean} `true` for a `.js`, `.mjs` or `.cjs` path.
   */
  static isSourcePath(filePath) {
    return SourceTree.EXTENSIONS.has(path.extname(filePath));
  }


  /**
   * Tell whether a path is excluded from the scan.
   *
   * @param {string} filePath - Path to test.
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones.
   * @returns {boolean} `true` when the path contains one of the substrings.
   */
  static isExcluded(filePath, excludes) {
    return [ ...SourceTree.HARDCODED_EXCLUDES, ...excludes ].some((part) => filePath.includes(part));
  }


  /**
   * List the source files under a directory.
   *
   * Guarantees:
   *   - Inside a git checkout a file its ignore rules cover is never listed, and a tracked or untracked file
   *     they do not cover is.
   *   - The order is the name order of a tree walk, inside a checkout and outside one.
   *
   * @param {string} rootDir - Directory to list.
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones.
   * @yields {string} Path of each source file that is not excluded, directories and files in name order.
   */
  static *listFiles(rootDir, excludes) {
    // Contract:
    // Inside a git checkout a file the checkout's ignore rules cover is NEVER listed, while a tracked file and an
    // untracked file they do not cover are. Outside a checkout, or when git cannot be asked, every file of the
    // tree is listed.

    // Contract:
    // The files come in the name order of a tree walk — a directory at the place of its own name among its
    // siblings — whether git named them or the walk found them.

    // guard: outside a checkout nothing declares which files are the project's own, so the tree is walked
    const known = SourceTree.#findKnownFiles(rootDir);
    if (known === null) {
      /** @type {Iterable<string>} */
      const walked = SourceTree.#listWalked(rootDir, excludes);
      yield* walked;
      return;
    }

    // git answers in the byte order of whole paths; the report keeps the order of a walk
    for (const segments of known.toSorted(SourceTree.#compareSegments)) {
      // guard: an excluded path, and a path that names no source file, is not scanned
      const filePath = path.join(rootDir, ...segments);
      if (SourceTree.isExcluded(filePath, excludes) || !SourceTree.isSourcePath(filePath)) {
        continue;
      }

      // git also names a file the working tree no longer holds, and a link or a nested checkout
      if (SourceTree.#isRegularFile(filePath)) {
        yield filePath;
      }
    }
  }


  /**
   * Ask git for the files it knows below a directory.
   *
   * @param {string} rootDir - Directory to ask about.
   * @returns {string[][] | null} Each known path as its segments, relative to the directory; `null` when the
   *   directory is in no checkout or git cannot be asked.
   */
  static #findKnownFiles(rootDir) {
    try {
      // one call names the tracked files and the untracked ones no ignore rule covers
      /** @type {ExecFileSyncOptionsWithStringEncoding} */
      const options = {
        cwd: rootDir,
        encoding: SourceTree.ENCODING,
        stdio: [ "ignore", "pipe", "ignore" ],
        maxBuffer: SourceTree.GIT_MAX_BYTES,
      };
      const printed = childProcess.execFileSync(SourceTree.GIT, [ ...SourceTree.GIT_KNOWN_ARGS ], options);

      // git names a file left unmerged by a conflict once per side, so each path is taken once
      return [ ...new Set(printed.split(SourceTree.GIT_PATH_END)) ]
        .filter((relPath) => relPath !== "")
        .map((relPath) => relPath.split(SourceTree.GIT_SEPARATOR));
    }
    // no git on the machine, a directory outside any checkout, or an answer git could not give
    catch {
      return null;
    }
  }


  /**
   * Order two paths as a tree walk meets them.
   *
   * @param {readonly string[]} one - Segments of the first path.
   * @param {readonly string[]} other - Segments of the second path.
   * @returns {number} A negative number when the first path comes first, a positive one when the second does,
   *   zero for the same path.
   */
  static #compareSegments(one, other) {
    // the first segment that differs decides, as the walk sorts the entries of one directory by name
    const shared = Math.min(one.length, other.length);
    for (let index = 0; index < shared; index += 1) {
      if (one[index] !== other[index]) {
        return one[index] < other[index] ? -1 : 1;
      }
    }
    return one.length - other.length;
  }


  /**
   * Tell whether a path names a regular file in the working tree.
   *
   * @param {string} filePath - Path to test.
   * @returns {boolean} `true` for a regular file; `false` for a link, a directory or a path that is gone.
   */
  static #isRegularFile(filePath) {
    try {
      return nodeFs.lstatSync(filePath).isFile();
    }
    // a path that cannot be looked at is not a file to scan
    catch {
      return false;
    }
  }


  /**
   * Walk a directory tree for its source files.
   *
   * @param {string} rootDir - Directory to walk.
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones.
   * @yields {string} Path of each source file that is not excluded, directories and files in name order.
   */
  static *#listWalked(rootDir, excludes) {
    // guard: a directory that cannot be listed holds nothing to check
    /** @type {nodeFs.Dirent[]} */
    let entries;
    try {
      entries = nodeFs.readdirSync(rootDir, { withFileTypes: true });
    }
    // an unreadable directory is passed over, the walk goes on
    catch {
      return;
    }

    // name order keeps the report the same from run to run
    entries.sort((one, other) => (one.name < other.name ? -1 : Number(one.name > other.name)));
    for (const entry of entries) {
      // guard: an excluded directory excludes everything below it, so the walk never enters it
      const entryPath = path.join(rootDir, entry.name);
      if (SourceTree.isExcluded(entryPath, excludes)) {
        continue;
      }
      if (entry.isDirectory()) {
        /** @type {Iterable<string>} */
        const nested = SourceTree.#listWalked(entryPath, excludes);
        yield* nested;
      }
      else if (entry.isFile() && SourceTree.isSourcePath(entryPath)) {
        yield entryPath;
      }
    }
  }


  /**
   * Read a source file.
   *
   * @param {string} filePath - Path of the file.
   * @returns {string | null} Text of the file, or `null` when it cannot be read.
   */
  static readText(filePath) {
    try {
      return nodeFs.readFileSync(filePath, SourceTree.ENCODING);
    }
    // a file that vanished or cannot be read is reported to the caller as absent
    catch {
      return null;
    }
  }
}


module.exports.SourceTree = SourceTree;
