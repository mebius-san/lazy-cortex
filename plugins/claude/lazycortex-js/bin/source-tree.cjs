const childProcess = require("node:child_process");
const nodeFs = require("node:fs");
const path = require("node:path");

// waiver: the index of jscf/ loads the command, which loads this lister; the settings class is taken directly
const { JscfConfig } = require("./jscf/config.cjs");

/**
 * @import { SpawnSyncOptionsWithStringEncoding, SpawnSyncReturns } from "node:child_process"
 */


// ----------------------------------------------------------------------------------------
/**
 * Lister of the JavaScript source files a checker phase or a test run sees under a path.
 *
 * Inside a git checkout the files of a directory are the ones git knows there: tracked ones and untracked ones
 * its ignore rules do not cover. What a project ignores it declares not its own, and is never listed, unless the
 * named directory itself is ignored as a whole. Outside a checkout every file of the tree is listed. Asked to, it
 * lists a directory without what its project's settings exclude. Run as a script, it prints the files of every
 * target, each ended by a NUL character, for the shell runners.
 */
class SourceTree
{
  // Extensions of the files the checker reads.
  static EXTENSIONS = new Set([ ".js", ".mjs", ".cjs" ]);

  // Path parts that are never scanned, whatever the settings exclude.
  static HARDCODED_EXCLUDES = Object.freeze([ "node_modules" ]);

  // Program asked for the files a checkout knows.
  static GIT = "git";

  // Arguments that make the program print the root of the checkout it runs in, and fail outside one.
  static GIT_TOPLEVEL_ARGS = Object.freeze([ "rev-parse", "--show-toplevel" ]);

  // Arguments that make the program exit 0 exactly when the directory it runs in is ignored as a whole.
  static GIT_CHECK_IGNORE_ARGS = Object.freeze([ "check-ignore", "-q", "." ]);

  // Arguments that make the program print the tracked files and the untracked ones no ignore rule covers, below
  // the directory it runs in, each relative to that directory and ended by a NUL.
  static GIT_KNOWN_ARGS = Object.freeze([ "ls-files", "-z", "--cached", "--others", "--exclude-standard" ]);

  // Exit code of the program that means the answer is yes.
  static GIT_YES = 0;

  // Character that ends each path in the program's answer, and each path this script prints.
  static GIT_PATH_END = "\0";

  // Separator of the segments of a path the program prints, on every platform.
  static GIT_SEPARATOR = "/";

  // Most bytes of the program's answer that are read: room for a few million paths.
  static GIT_MAX_BYTES = 512 * 1024 * 1024;

  // Flag of the script that adds one excluded path part; it takes a value.
  static FLAG_EXCLUDE = "--exclude";

  // Flag of the script that makes every directory target follow the excludes of its project's settings.
  static FLAG_PROJECT_EXCLUDES = "--project-excludes";

  // Usage line of the script.
  static USAGE = "usage: source-tree.cjs [--project-excludes] [--exclude SUBSTRING]... TARGET...\n";

  // Exit code of a finished listing.
  static EXIT_OK = 0;

  // Exit code of a command line the script cannot read.
  static EXIT_USAGE = 2;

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
   * An exclude that starts with a slash also covers every path whose absolute form begins with it.
   *
   * Guarantees:
   *   - An exclude that starts with a slash covers every path whose absolute form begins with it, however the path
   *     is spelled.
   *
   * Notes:
   *   - A relative path is resolved against the working directory of the process for that comparison.
   *
   * @param {string} filePath - Path to test.
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones; one that
   *   starts with a slash is also compared with the start of the absolute path.
   * @returns {boolean} `true` when the path contains one of the substrings, or its absolute form begins with one
   *   that starts with a slash.
   */
  static isExcluded(filePath, excludes) {
    // Contract:
    // An exclude that starts with a slash covers every path whose absolute form begins with it, however the path
    // is spelled; a relative path is taken against the working directory of the process.

    // an exclude that starts with a slash is an absolute path, which a relative path is resolved to be compared with
    const absolute = path.resolve(filePath);
    return [ ...SourceTree.HARDCODED_EXCLUDES, ...excludes ]
      .some((part) => filePath.includes(part) || (part.startsWith("/") && absolute.startsWith(part)));
  }


  /**
   * List the source files a check of one target path covers.
   *
   * Guarantees:
   *   - A source file named explicitly is listed whatever git ignores and whatever the excludes say.
   *   - A directory yields the files `listFiles` lists under it, each spelled under the target as given.
   *   - A path that names neither yields nothing.
   *
   * Notes:
   *   - Reads the file system to tell a file from a directory, following a link.
   *   - For a directory, runs `git` as blocking subprocesses and may write to stderr, as `listFiles` does.
   *
   * @param {string} target - File or directory path, as the caller spelled it.
   * @param {readonly string[]} excludes - Substrings that exclude a path below a directory, on top of the
   *   hardcoded ones; one that starts with a slash is also compared with the start of the absolute path.
   * @yields {string} Path of each source file the check covers.
   */
  static *listTarget(target, excludes) {
    // Contract:
    // A source file named explicitly is ALWAYS listed, whatever git ignores; a directory yields exactly the files
    // `listFiles` lists under it, each spelled as the target followed by its path below the target.

    // an explicitly named file is checked as named
    const stats = SourceTree.#statOf(target);
    if (stats?.isFile() === true) {
      if (SourceTree.isSourcePath(target)) {
        yield target;
      }
      return;
    }

    // guard: a path that is no directory either holds nothing to check
    if (stats?.isDirectory() !== true) {
      return;
    }

    // each file keeps the target's own spelling in front of its path below the target
    const head = target.replace(/\/+$/, "") || target;
    for (const filePath of SourceTree.listFiles(target, excludes)) {
      yield `${head}${path.sep}${path.relative(target, filePath)}`;
    }
  }


  /**
   * List the source files under a directory.
   *
   * Guarantees:
   *   - Inside a git checkout a file its ignore rules cover is never listed, and a tracked or untracked file
   *     they do not cover is; a directory git ignores as a whole is listed in full.
   *   - Outside a checkout, and when git cannot list the directory (announced on stderr), every file of the tree
   *     is listed.
   *   - The order is the name order of a tree walk, inside a checkout and outside one.
   *
   * Notes:
   *   - Runs up to three `git` commands as blocking subprocesses in the directory, before the first file is
   *     yielded.
   *   - Writes one line to stderr when git fails to list the files of a directory inside a checkout.
   *   - Reads the file system for every file git names, and for every directory of a walk.
   *
   * @param {string} rootDir - Directory to list.
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones; one that
   *   starts with a slash is also compared with the start of the absolute path.
   * @yields {string} Path of each source file that is not excluded, directories and files in name order.
   */
  static *listFiles(rootDir, excludes) {
    // Contract:
    // Inside a git checkout a file the checkout's ignore rules cover is NEVER listed, while a tracked file and an
    // untracked file they do not cover are, unless git ignores the named directory itself, which is listed in
    // full. Outside a checkout, or when git cannot be asked, every file of the tree is listed; a git listing that
    // fails inside a checkout is announced on stderr, never passed over silently.

    // Contract:
    // The files come in the name order of a tree walk — a directory at the place of its own name among its
    // siblings — whether git named them or the walk found them.

    // Domain(pytool.scan-exclusions):
    // # Git-ignored paths stay out of a directory scan
    // A directory scan sees what the repository itself sees: tracked files and new files the repository does not
    // ignore. Anything the repository ignores, such as installed third-party packages or build output, is somebody
    // else's code and is never checked or run by a scan that only passes through it. A path named on purpose is
    // still checked: a single file always, and a directory that is ignored as a whole is scanned in full. Outside a
    // repository no ignore rule exists and the whole directory is scanned.

    // guard: without a say from git nothing declares which files are the project's own, so the tree is walked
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
   * Print the source files of every target named on the command line, each ended by a NUL character.
   *
   * Notes:
   *   - Writes the listing to stdout, and the usage line to stderr for a command line without a target.
   *   - Runs `git` as blocking subprocesses for every directory target, and may write to stderr, as `listFiles`
   *     does.
   *   - With `--project-excludes`, reads the nearest `package.json` of every directory target from disk and runs
   *     `git` as a blocking subprocess to find the checkout root.
   *
   * @param {readonly string[]} argv - Arguments after the script name: `--exclude <part>` pairs, the flag
   *   `--project-excludes`, which lists every directory target without what its own project's settings exclude,
   *   and the targets.
   * @param {string} cwd - Directory the script runs in; project settings are looked up for targets resolved
   *   against it.
   * @returns {number} Exit code of the run: 0 after the listing, 2 for a command line without a target.
   */
  static main(argv, cwd) {
    // the excluded parts and the targets, in the order given
    /** @type {string[]} */
    const excludes = [];
    /** @type {string[]} */
    const targets = [];
    let isFollowingProject = false;
    let index = 0;
    while (index < argv.length) {
      if (argv[index] === SourceTree.FLAG_EXCLUDE && index + 1 < argv.length) {
        excludes.push(argv[index + 1]);
        index += 2;
      }
      else if (argv[index] === SourceTree.FLAG_PROJECT_EXCLUDES) {
        isFollowingProject = true;
        index += 1;
      }
      else {
        targets.push(argv[index]);
        index += 1;
      }
    }

    // guard: a run without a target has nothing to list
    if (targets.length === 0) {
      process.stderr.write(SourceTree.USAGE);
      return SourceTree.EXIT_USAGE;
    }

    // NUL-ended so that any file name survives the shell's read loop
    const listed = targets.flatMap((target) => {
      const fromProject = isFollowingProject ? SourceTree.listProjectExcludes(target, cwd) : [];
      return [ ...SourceTree.listTarget(target, [ ...fromProject, ...excludes ]) ];
    });
    process.stdout.write(listed.map((filePath) => `${filePath}${SourceTree.GIT_PATH_END}`).join(""));
    return SourceTree.EXIT_OK;
  }


  /**
   * List the excludes of a target's project that apply to a scan of it.
   *
   * Guarantees:
   *   - The result is always empty for a target that is not a directory, so a file named explicitly is listed
   *     whatever the project's settings exclude.
   *   - For a directory the result is exactly what the settings of the directory's own project give for it.
   *
   * Notes:
   *   - Reads the file system and the nearest `package.json` of the target directory.
   *   - Runs `git` as a blocking subprocess to find the checkout root.
   *
   * @param {string} target - File or directory path, as the caller spelled it.
   * @param {string} cwd - Directory the path is relative to.
   * @returns {string[]} The excludes of the settings of the project the target directory sits in that apply to a
   *   scan of it; empty for a target that is not a directory, so a file named explicitly is listed whatever the
   *   excludes say.
   */
  static listProjectExcludes(target, cwd) {
    // Contract:
    // For a target that is not a directory the result is ALWAYS empty, so a file named explicitly is listed
    // whatever the project's settings exclude. For a directory the result is exactly what the settings of that
    // directory's own project give for it, and no other exclude list contributes to it.

    // guard: only a directory is scanned through its project's excludes; a named file is listed as named
    const targetPath = path.resolve(cwd, target);
    if (SourceTree.#statOf(targetPath)?.isDirectory() !== true) {
      return [];
    }

    // the settings are looked up from the target, so a nested run finds the settings of its own project
    return JscfConfig.load(targetPath).listExcludesFor(cwd, targetPath);
  }


  /**
   * Ask git for the files it knows below a directory.
   *
   * Notes:
   *   - Runs up to three `git` commands as blocking subprocesses in the directory.
   *   - Writes `source-tree: git ls-files failed in <directory>; walking it in full` to stderr when the listing
   *     fails inside a checkout.
   *
   * @param {string} rootDir - Directory to ask about.
   * @returns {string[][] | null} Each known path as its segments, relative to the directory; `null` when git has
   *   no say, so the caller walks the tree.
   */
  static #findKnownFiles(rootDir) {
    // guard: outside a checkout no ignore rule applies
    const top = SourceTree.#runGit(rootDir, SourceTree.GIT_TOPLEVEL_ARGS);
    if (top === null || top.status !== SourceTree.GIT_YES) {
      return null;
    }

    // guard: a directory git ignores as a whole was named on purpose, so all of it is listed
    const ignored = SourceTree.#runGit(rootDir, SourceTree.GIT_CHECK_IGNORE_ARGS);
    if (ignored === null || ignored.status === SourceTree.GIT_YES) {
      return null;
    }

    // guard: a listing git refuses leaves the walk as the fallback, announced so the wider scan is not silent
    const listed = SourceTree.#runGit(rootDir, SourceTree.GIT_KNOWN_ARGS);
    if (listed === null || listed.status !== SourceTree.GIT_YES) {
      process.stderr.write(`source-tree: git ls-files failed in ${rootDir}; walking it in full\n`);
      return null;
    }

    // git names a file left unmerged by a conflict once per side, so each path is taken once
    return [ ...new Set(listed.stdout.split(SourceTree.GIT_PATH_END)) ]
      .filter((relPath) => relPath !== "")
      .map((relPath) => relPath.split(SourceTree.GIT_SEPARATOR));
  }


  /**
   * Run one git command in a directory.
   *
   * @param {string} rootDir - Directory the command runs in.
   * @param {readonly string[]} args - The git arguments.
   * @returns {SpawnSyncReturns<string> | null} The finished command; `null` when git cannot be started there or
   *   its answer does not fit.
   */
  static #runGit(rootDir, args) {
    // the answer is read whole; what git says on stderr is not the caller's concern
    /** @type {SpawnSyncOptionsWithStringEncoding} */
    const options = {
      cwd: rootDir,
      encoding: SourceTree.ENCODING,
      stdio: [ "ignore", "pipe", "ignore" ],
      maxBuffer: SourceTree.GIT_MAX_BYTES,
    };
    const finished = childProcess.spawnSync(SourceTree.GIT, [ ...args ], options);

    // no git on the machine, a directory that is gone, or an answer too long to read
    return finished.error === undefined ? finished : null;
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
   * Look at what a path names, following a link.
   *
   * @param {string} target - Path to look at.
   * @returns {nodeFs.Stats | null} What the path names; `null` when it names nothing that can be looked at.
   */
  static #statOf(target) {
    try {
      return nodeFs.statSync(target);
    }
    // a path that is gone or cannot be looked at names nothing to check
    catch {
      return null;
    }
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
   * @param {readonly string[]} excludes - Substrings that exclude a path, on top of the hardcoded ones; one that
   *   starts with a slash is also compared with the start of the absolute path.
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

// run as a script, the module prints the listing; required as a module, it has no effect
if (require.main === module) {
  process.exitCode = SourceTree.main(process.argv.slice(2), process.cwd());
}
