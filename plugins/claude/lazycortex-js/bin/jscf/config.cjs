const childProcess = require("node:child_process");
const nodeFs = require("node:fs");
const path = require("node:path");

/**
 * @import { ExecFileSyncOptionsWithStringEncoding } from "node:child_process"
 * @import { ConfigValues } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Matcher of the path keys of the `overrides` setting.
 */
class OverrideGlob
{
  // Pattern that splits a glob into its wildcard tokens and the literal text between them.
  static TOKEN_RE = /(\*\*\/|\*\*|\*|\?)/;

  // Pattern that finds the characters a regular expression reads as syntax.
  static ESCAPE_RE = /[.*+?^${}()|[\]\\]/g;

  // Replacement that puts a backslash in front of a matched character.
  static ESCAPED = "\\$&";

  // Pattern that tells a glob from a plain path prefix.
  static WILDCARD_RE = /[*?]/;

  // Pattern that finds the slashes ending a path prefix.
  static TRAILING_SLASH_RE = /\/+$/;

  // Regular expression source each wildcard token turns into.
  static TOKEN_SOURCES = new Map([
    [ "**/", "(?:.*/)?" ],
    [ "**", ".*" ],
    [ "*", "[^/]*" ],
    [ "?", "[^/]" ],
  ]);


  /**
   * Compile a path glob into a pattern over a posix path relative to the project root.
   *
   * @param {string} glob - Glob where `**` spans any run of segments and `*` or `?` stay inside one segment.
   * @returns {RegExp} Pattern that matches a whole path.
   */
  static compile(glob) {
    // a wildcard token becomes its source, anything else is literal text
    /** @type {(token: string) => string} */
    const toSource = (token) => OverrideGlob.TOKEN_SOURCES.get(token)
      ?? token.replace(OverrideGlob.ESCAPE_RE, OverrideGlob.ESCAPED);
    const pieces = glob.split(OverrideGlob.TOKEN_RE).map(toSource);
    return new RegExp(`^${pieces.join("")}$`);
  }


  /**
   * Tell whether an override key covers a path.
   *
   * @param {string} relPath - Posix path of the file relative to the project root.
   * @param {string} key - Override key, a glob or a plain path prefix.
   * @returns {boolean} `true` when the key covers the path.
   */
  static isMatch(relPath, key) {
    // a key without wildcards names a directory or file and everything below it
    if (!OverrideGlob.WILDCARD_RE.test(key)) {
      const prefix = key.replace(OverrideGlob.TRAILING_SLASH_RE, "");
      return relPath === prefix || relPath.startsWith(`${prefix}/`);
    }

    // a glob covers the whole path, never a prefix of it
    return OverrideGlob.compile(key).test(relPath);
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Settings of one checker run, read from the project's `package.json`.
 */
class JscfConfig
{
  // Name of the file the settings live in.
  static PACKAGE_FILE = "package.json";

  // Key of the plugin's object inside the package file.
  static PLUGIN_KEY = "lazy-js";

  // Key of the checker's object inside the plugin's object.
  static CHECKER_KEY = "jscf";

  // Key of the per-path overrides inside the checker's object.
  static OVERRIDES_KEY = "overrides";

  // Key of the excluded path parts inside the checker's object.
  static EXCLUDE_KEY = "exclude";

  // Program asked for the checkout root.
  static GIT = "git";

  // Arguments that make the program print the checkout root.
  static GIT_TOPLEVEL_ARGS = Object.freeze([ "rev-parse", "--show-toplevel" ]);

  /**
   * Encoding of every text the checker reads.
   *
   * @type {BufferEncoding}
   */
  static ENCODING = "utf8";

  // Longest line accepted when the settings name no other limit.
  static DEF_MAX_LINE_LENGTH = 117;

  // What a test file is exempt from: it keeps the literals it compares results with, and it imports the one
  // source file it exercises directly.
  // waiver: keys repeat the setting names of package.json
  // eslint-disable-next-line camelcase
  static TEST_FILE_SETTINGS = Object.freeze({ check_magic_literal: false, check_index_imports: false });

  // Overrides shipped with the checker.
  static DEFAULT_OVERRIDES = Object.freeze({
    "**/*.test.js": JscfConfig.TEST_FILE_SETTINGS,
    "**/*.test.mjs": JscfConfig.TEST_FILE_SETTINGS,
    "**/*.test.cjs": JscfConfig.TEST_FILE_SETTINGS,
  });

  // Value of every setting the package file leaves out.
  // waiver: keys repeat the setting names of package.json
  static DEFAULTS = Object.freeze({
    // eslint-disable-next-line camelcase
    max_line_length: JscfConfig.DEF_MAX_LINE_LENGTH,
    // eslint-disable-next-line camelcase
    check_imports: true,
    // eslint-disable-next-line camelcase
    check_docstrings: true,
    // eslint-disable-next-line camelcase
    check_docstring_content: true,
    // eslint-disable-next-line camelcase
    check_line_length: true,
    // eslint-disable-next-line camelcase
    check_code_format: true,
    // eslint-disable-next-line camelcase
    check_block_comments: true,
    // eslint-disable-next-line camelcase
    check_magic_literal: true,
    // eslint-disable-next-line camelcase
    check_language: true,
    // eslint-disable-next-line camelcase
    check_index_imports: true,
    // eslint-disable-next-line camelcase
    allowed_languages: Object.freeze([ "english" ]),
    // eslint-disable-next-line camelcase
    spec_link_paths: Object.freeze([]),
    // eslint-disable-next-line camelcase
    banned_docstring_phrases: Object.freeze([]),
    // eslint-disable-next-line camelcase
    extra_docstring_sections: Object.freeze([]),
    // eslint-disable-next-line camelcase
    private_name_allowlist: Object.freeze([]),
    // eslint-disable-next-line camelcase
    allowed_magic_numbers: Object.freeze([]),
    // eslint-disable-next-line camelcase
    allowed_magic_strings: Object.freeze([]),
    // eslint-disable-next-line camelcase
    allowed_import_aliases: Object.freeze([]),
    exclude: Object.freeze([]),
    overrides: JscfConfig.DEFAULT_OVERRIDES,
  });

  /**
   * Settings before any per-path override, keyed by the names the package file uses.
   *
   * @type {ConfigValues}
   */
  values;

  /**
   * Directory of the package file the settings came from, or `null` when none was found.
   *
   * @type {string | null}
   */
  projectRoot;


  /**
   * Record the settings of a run.
   *
   * @param {ConfigValues} values - Settings before any per-path override.
   * @param {string | null} projectRoot - Directory of the package file, or `null` when none was found.
   */
  constructor(values, projectRoot) {
    // the settings are fixed for the run, apart from what the command line switches off
    this.values = values;
    this.projectRoot = projectRoot;
  }


  /**
   * Find the root of the checkout a directory sits in.
   *
   * Notes:
   *   - Runs `git rev-parse --show-toplevel` as a blocking subprocess in the directory asked about.
   *
   * @param {string} startDir - Directory to ask about.
   * @returns {string} Top level of the checkout, or `startDir` itself outside a checkout.
   */
  static findCheckoutRoot(startDir) {
    try {
      // git prints the top level of the checkout the directory belongs to
      /** @type {ExecFileSyncOptionsWithStringEncoding} */
      const options = { cwd: startDir, encoding: JscfConfig.ENCODING, stdio: [ "ignore", "pipe", "ignore" ] };
      const printed = childProcess.execFileSync(JscfConfig.GIT, [ ...JscfConfig.GIT_TOPLEVEL_ARGS ], options).trim();
      return printed === "" ? startDir : printed;
    }
    // no git on the machine, or a directory outside any checkout: the search stays in the directory itself
    catch {
      return startDir;
    }
  }


  /**
   * Name a directory by its real path, every symbolic link along it followed.
   *
   * Notes:
   *   - Reads the file system to resolve the links.
   *
   * @param {string} dir - Directory to name.
   * @returns {string} The real path, or the absolute path as written when the directory does not exist.
   */
  static #realPath(dir) {
    try {
      // the file system follows every link of the path
      return nodeFs.realpathSync(dir);
    }
    // a directory that does not exist has no links to follow
    catch {
      return path.resolve(dir);
    }
  }


  /**
   * Find the nearest directory that holds a package file.
   *
   * Notes:
   *   - Reads the file system on every directory of the climb.
   *   - Runs `git` as a blocking subprocess to find the checkout root.
   *
   * @param {string} startDir - Directory the search starts in.
   * @returns {string | null} The directory, never above the checkout root, or `null` when there is none.
   */
  static findPackageDir(startDir) {
    // the walk stops at the checkout root, so a neighbouring project never lends its settings; git names the root
    // by its real path, so each directory of the climb is compared by its real path too
    const rootDir = JscfConfig.#realPath(JscfConfig.findCheckoutRoot(startDir));
    let currDir = path.resolve(startDir);
    while (true) {
      if (nodeFs.existsSync(path.join(currDir, JscfConfig.PACKAGE_FILE))) {
        return currDir;
      }

      // guard: the checkout root, or the top of the file system, ends the climb
      if (JscfConfig.#realPath(currDir) === rootDir || path.dirname(currDir) === currDir) {
        return null;
      }
      currDir = path.dirname(currDir);
    }
  }


  /**
   * Load the settings that apply to a target.
   *
   * Notes:
   *   - Reads the nearest package file from disk; a file that cannot be read or parsed leaves every setting at
   *     its default.
   *   - Runs `git` as a blocking subprocess to find the checkout root.
   *
   * @param {string} startDir - Directory of the target being checked.
   * @returns {JscfConfig} The defaults, overridden by what the nearest package file sets.
   */
  static load(startDir) {
    // guard: no package file in reach, every setting keeps its default
    const packageDir = JscfConfig.findPackageDir(startDir);
    if (packageDir === null) {
      return new JscfConfig({ ...JscfConfig.DEFAULTS }, null);
    }

    // a package file that cannot be read or parsed must not stop the check
    /** @type {unknown} */
    let section;
    try {
      const packagePath = path.join(packageDir, JscfConfig.PACKAGE_FILE);
      const parsed = JSON.parse(nodeFs.readFileSync(packagePath, JscfConfig.ENCODING));
      section = parsed?.[JscfConfig.PLUGIN_KEY]?.[JscfConfig.CHECKER_KEY] ?? {};
    }
    // the defaults stand for a malformed file
    catch {
      return new JscfConfig({ ...JscfConfig.DEFAULTS }, packageDir);
    }

    // guard: a section that is not an object configures nothing
    if (typeof section !== "object" || section === null || Array.isArray(section)) {
      return new JscfConfig({ ...JscfConfig.DEFAULTS }, packageDir);
    }

    // the shipped overrides stay unless the project redefines the same key; project entries come last, in the
    // project's own order, and win
    /** @type {unknown} */
    const ownOverrides = Reflect.get(section, JscfConfig.OVERRIDES_KEY);
    const isUsable = typeof ownOverrides === "object" && ownOverrides !== null && !Array.isArray(ownOverrides);
    const own = new Map(isUsable ? Object.entries(ownOverrides) : []);
    const shipped = Object.entries(JscfConfig.DEFAULT_OVERRIDES).filter(([ key ]) => !own.has(key));
    const overrides = Object.fromEntries([ ...shipped, ...own ]);
    return new JscfConfig({ ...JscfConfig.DEFAULTS, ...section, overrides }, packageDir);
  }


  /**
   * Resolve the settings of one file by applying the per-path overrides.
   *
   * @param {string} filePath - Absolute path of the file.
   * @param {string} rootDir - Directory the override keys are relative to.
   * @returns {ConfigValues} The settings with every matching override applied, the last match winning.
   */
  resolveForFile(filePath, rootDir) {
    // override keys are written relative to the project root and with forward slashes
    const relPath = path.relative(rootDir, filePath).split(path.sep).join(path.posix.sep);
    const effective = { ...this.values };
    for (const [ key, overrideValues ] of Object.entries(this.values.overrides ?? {})) {
      if (OverrideGlob.isMatch(relPath, key) && typeof overrideValues === "object" && overrideValues !== null) {
        Object.assign(effective, overrideValues);
      }
    }
    return effective;
  }


  /**
   * List the path parts the settings exclude from a scan.
   *
   * An exclude that starts with a slash covers that path of the project only and comes back with the project root in
   * front of it, spelled as the target spells it; any other exclude comes back as written.
   *
   * Guarantees:
   *   - With a project root known, an exclude that starts with a slash is returned anchored at that root, spelled
   *     as the target spells it, so it matches the start of the scanned paths even across a symbolic link.
   *
   * @param {string} targetPath - Absolute path of the target being scanned.
   * @returns {string[]} The excludes of the settings; empty when the setting is absent or not a list.
   */
  listExcludes(targetPath) {
    // Contract:
    // With a project root known, an exclude that starts with a slash is a path from that root and is returned
    // anchored at it, spelled the way `targetPath` spells it, so that it matches the start of the paths scanned
    // under the target even across a symbolic link.

    const excludes = JscfConfig.readStrings(this.values, JscfConfig.EXCLUDE_KEY);

    // guard: without a project there is no root to put in front of an exclude
    if (this.projectRoot === null) {
      return excludes;
    }

    // links are resolved, so a target reached through one is still placed inside the project
    const realRoot = nodeFs.realpathSync(this.projectRoot);
    const realTarget = nodeFs.existsSync(targetPath) ? nodeFs.realpathSync(targetPath) : targetPath;
    return excludes.map((exclude) => {
      // guard: an exclude without a leading slash is a plain part of a path
      if (!exclude.startsWith("/")) {
        return exclude;
      }

      // the scanned files are spelled under the target: an exclude that covers it all becomes the target itself, and
      // one that lies below it takes the target's spelling
      const covered = `${realRoot}${exclude}`;
      if (`${realTarget}/`.startsWith(covered)) {
        return targetPath;
      }
      return covered.startsWith(`${realTarget}/`) ? `${targetPath}${covered.slice(realTarget.length)}` : covered;
    });
  }


  /**
   * List the excludes that still apply to a scan of one target.
   *
   * An exclude that names one of the path segments of the target relative to the run's directory is left out, and so
   * is an exclude starting with a slash that covers the target. A directory that was asked for explicitly is thus
   * never hidden by either. A segment is named alike with and without a trailing slash.
   *
   * Guarantees:
   *   - An exclude that names one of the target's path segments, compared without a trailing slash, is never
   *     returned.
   *   - An exclude that starts with a slash and covers the target is never returned.
   *   - An exclude that does not start with a slash and names none of the target's path segments is returned
   *     unchanged.
   *   - The returned excludes keep the order of the settings.
   *
   * @param {string} cwd - Directory the run was started in; the target is spelled relative to it.
   * @param {string} targetPath - Absolute path of the target being scanned.
   * @returns {string[]} The excludes of the settings that apply to a scan of the target.
   */
  listExcludesFor(cwd, targetPath) {
    // Contract:
    // An exclude of the settings that names one of the path segments of the target relative to `cwd`, compared
    // without a trailing slash, is NEVER returned. An exclude that starts with a slash is a path from the project
    // root, and one that covers the target is NEVER returned either. A directory asked for explicitly is thus
    // never hidden by either.

    // an exclude written with a trailing slash names a directory, and is compared without the slash
    const targetParts = path.relative(cwd, targetPath).split(path.sep);
    const slashes = OverrideGlob.TRAILING_SLASH_RE;
    return this.listExcludes(targetPath).filter((exclude) => !targetParts.includes(exclude.replace(slashes, ""))
      && !(exclude.startsWith("/") && `${targetPath}/`.startsWith(exclude)));
  }


  /**
   * Read a setting that lists strings.
   *
   * @param {ConfigValues} values - Settings of a file.
   * @param {string} key - Name of the setting.
   * @returns {string[]} The strings of the list; empty for a setting that is not a list.
   */
  static readStrings(values, key) {
    return Array.isArray(values[key]) ? values[key].filter((entry) => typeof entry === "string") : [];
  }
}


module.exports.OverrideGlob = OverrideGlob;
module.exports.JscfConfig = JscfConfig;
