const nodeFs = require("node:fs");
const path = require("node:path");

// waiver: bin/ holds entry scripts, not a package; the shared source lister is one, so it has no index
const { SourceTree } = require("../source-tree.cjs");

const { JscfConfig } = require("./config.cjs");
const { FileAnalyzer } = require("./file-analyzer.cjs");

/**
 * @import { Finding } from "./types.cjs"
 */


// ----------------------------------------------------------------------------------------
/**
 * Error of a command line the checker cannot read.
 */
class UsageError extends Error
{
}



// ----------------------------------------------------------------------------------------
/**
 * What a command line asks the checker to do.
 */
class CliRequest
{
  // Flags that switch a setting off, each with the setting it switches.
  static SWITCHES = new Map([
    [ "--no-imports", "check_imports" ],
    [ "--no-docstrings", "check_docstrings" ],
    [ "--no-line-length", "check_line_length" ],
    [ "--no-code-format", "check_code_format" ],
  ]);

  // Flag that adds one excluded path part; it takes a value.
  static FLAG_EXCLUDE = "--exclude";

  // Flag that sets the line limit; it takes a value.
  static FLAG_MAX_LENGTH = "--max-line-length";

  // Flag that keeps the settings' excludes for a single named file.
  static FLAG_HONOR = "--honor-excludes";

  // Prefix of every flag.
  static FLAG_PREFIX = "--";

  // Sign that joins a flag to its value.
  static VALUE_SIGN = "=";

  // Pattern of a whole number.
  static INTEGER_RE = /^\d+$/;

  /**
   * Path to check, as written on the command line.
   *
   * @type {string}
   */
  target = ".";

  /**
   * Substrings that exclude a path, given on the command line.
   *
   * @type {string[]}
   */
  excludes = [];

  /**
   * Whether an explicitly named file obeys the excludes of the settings.
   *
   * @type {boolean}
   */
  isHonoringExcludes = false;

  /**
   * Settings the command line switches off.
   *
   * @type {string[]}
   */
  disabled = [];

  /**
   * Line-length limit given on the command line, or `null` when it gives none.
   *
   * @type {number | null}
   */
  maxLineLength = null;


  /**
   * Read a command line.
   *
   * @param {readonly string[]} args - Arguments after the script name.
   * @throws {UsageError} If an argument is not one the checker knows, or a flag lacks its value.
   */
  constructor(args) {
    const pending = [ ...args ];
    let hasTarget = false;
    while (pending.length > 0) {
      // a flag may carry its value after an equals sign or as the next argument
      const [ flag, inlineValue ] = CliRequest.#splitFlag(pending.shift() ?? "");
      const switched = CliRequest.SWITCHES.get(flag);
      if (switched !== undefined) {
        this.disabled.push(switched);
      }
      else if (flag === CliRequest.FLAG_HONOR) {
        this.isHonoringExcludes = true;
      }
      else if (flag === CliRequest.FLAG_EXCLUDE) {
        this.excludes.push(CliRequest.#takeValue(flag, inlineValue, pending));
      }
      else if (flag === CliRequest.FLAG_MAX_LENGTH) {
        this.maxLineLength = CliRequest.#parseLimit(CliRequest.#takeValue(flag, inlineValue, pending));
      }
      else if (!flag.startsWith(CliRequest.FLAG_PREFIX) && !hasTarget) {
        this.target = flag;
        hasTarget = true;
      }
      else {
        throw new UsageError(`unrecognized argument: ${flag}`);
      }
    }
  }


  /**
   * Split an argument into a flag and the value joined to it.
   *
   * @param {string} arg - One argument of the command line.
   * @returns {[ string, string | null ]} The flag and its joined value, or the argument and `null`.
   */
  static #splitFlag(arg) {
    const signAt = arg.indexOf(CliRequest.VALUE_SIGN);
    const isJoined = arg.startsWith(CliRequest.FLAG_PREFIX) && signAt > 0;
    return isJoined ? [ arg.slice(0, signAt), arg.slice(signAt + 1) ] : [ arg, null ];
  }


  /**
   * Take the value of a flag.
   *
   * @param {string} flag - Flag that needs a value.
   * @param {string | null} inlineValue - Value joined to the flag, or `null`.
   * @param {string[]} pending - Arguments not read yet; the value is taken from its front when not joined.
   * @returns {string} The value.
   * @throws {UsageError} If the command line ends before the value.
   */
  static #takeValue(flag, inlineValue, pending) {
    // guard: neither a joined value nor a next argument
    const value = inlineValue ?? pending.shift();
    if (value === undefined) {
      throw new UsageError(`argument ${flag}: expected one argument`);
    }
    return value;
  }


  /**
   * Read a line-length limit.
   *
   * @param {string} value - Value of the flag.
   * @returns {number} The limit.
   * @throws {UsageError} If the value is not a whole number.
   */
  static #parseLimit(value) {
    // guard: anything but digits is not a limit
    if (!CliRequest.INTEGER_RE.test(value)) {
      throw new UsageError(`argument ${CliRequest.FLAG_MAX_LENGTH}: invalid int value: '${value}'`);
    }
    return Number(value);
  }
}



// ----------------------------------------------------------------------------------------
/**
 * The `jscf` command: checks one file or every source file under a directory and prints the findings.
 */
class JscfCli
{
  // Exit code of a finished run.
  static EXIT_OK = 0;

  // Exit code of a run over a single file that is not JavaScript.
  static EXIT_SYNTAX = 1;

  // Exit code of a command line that cannot be read.
  static EXIT_USAGE = 2;

  // How the command is called, shown with a usage error.
  static USAGE = (
    "usage: jscf.cjs [path] [--exclude SUBSTRING]... [--honor-excludes] [--no-imports] [--no-docstrings]"
    + " [--no-line-length] [--no-code-format] [--max-line-length N]"
  );

  // Line that sums up the check of an explicitly named file the excludes cover.
  static MSG_SKIPPED = "Skipped: 1 excluded source file";

  // Noun the summary line counts findings with, in the singular.
  static NOUN_ISSUE = "issue";

  // Noun the summary line counts checked files with, in the singular.
  static NOUN_FILE = "source file";

  // Suffix that turns a noun of the summary line into its plural.
  static PLURAL_SUFFIX = "s";

  // Setting that lists the excluded path parts.
  static KEY_EXCLUDE = "exclude";

  // Setting that carries the project root to the rules.
  static KEY_PROJECT_ROOT = "project_root";

  // Setting that holds the line limit.
  static KEY_MAX_LENGTH = "max_line_length";

  /**
   * What the command line asks for.
   *
   * @type {CliRequest}
   */
  #request;

  /**
   * Directory relative paths are printed from.
   *
   * @type {string}
   */
  #cwd;

  /**
   * Absolute path of the target.
   *
   * @type {string}
   */
  #basePath;

  /**
   * Settings of the run.
   *
   * @type {JscfConfig}
   */
  #config;


  /**
   * Prepare a run.
   *
   * Notes:
   *   - Reads the file system to tell whether the target is a file.
   *   - Reads the project settings from disk and runs `git` as a blocking subprocess to find the checkout root.
   *
   * @param {CliRequest} request - What the command line asks for.
   * @param {string} cwd - Directory the command runs in.
   */
  constructor(request, cwd) {
    // the settings are looked up from the target, so a nested run finds the settings of its own project
    this.#request = request;
    this.#cwd = cwd;
    this.#basePath = path.resolve(cwd, request.target);
    this.#config = JscfConfig.load(JscfCli.#isFile(this.#basePath) ? path.dirname(this.#basePath) : this.#basePath);

    // the command line overrides the settings
    for (const setting of request.disabled) {
      this.#config.values[setting] = false;
    }
    if (request.maxLineLength !== null) {
      this.#config.values[JscfCli.KEY_MAX_LENGTH] = request.maxLineLength;
    }
  }


  /**
   * Tell whether a path names an existing file.
   *
   * @param {string} filePath - Path to test.
   * @returns {boolean} `true` for a regular file.
   */
  static #isFile(filePath) {
    return nodeFs.statSync(filePath, { throwIfNoEntry: false })?.isFile() ?? false;
  }


  /**
   * Print one line of the report.
   *
   * @param {string} text - Line to print.
   */
  static #print(text) {
    process.stdout.write(`${text}\n`);
  }


  /**
   * Build the summary line that closes a run.
   *
   * @param {number} findingCount - Findings the run reports.
   * @param {number} dirtyCount - Checked files with at least one finding.
   * @param {number} fileCount - Files the run checked.
   * @returns {string} The summary line, each noun in the number its count asks for.
   */
  static #summarize(findingCount, dirtyCount, fileCount) {
    // the checked files, named alike by both forms of the line
    const files = `${fileCount} ${JscfCli.#inflect(JscfCli.NOUN_FILE, fileCount)}`;

    // guard: a run without findings closes with the success line
    if (findingCount === 0) {
      return `Success: no issues found in ${files}`;
    }

    // a run with findings counts them and the files that hold them
    const issues = `${findingCount} ${JscfCli.#inflect(JscfCli.NOUN_ISSUE, findingCount)}`;
    return `Found ${issues} in ${dirtyCount} of ${files}`;
  }


  /**
   * Put a noun of the summary line in the number a count asks for.
   *
   * @param {string} noun - Noun in the singular.
   * @param {number} count - Count the noun follows.
   * @returns {string} The noun in the singular for a count of one, else in the plural.
   */
  static #inflect(noun, count) {
    return count === 1 ? noun : `${noun}${JscfCli.PLURAL_SUFFIX}`;
  }


  /**
   * Excludes the settings list, as they are written there.
   *
   * @type {string[]}
   */
  get #configExcludes() {
    return JscfConfig.readStrings(this.#config.values, JscfCli.KEY_EXCLUDE);
  }


  /**
   * Excludes of the settings that do not lie on the path of the target itself.
   *
   * @type {string[]}
   */
  get #trimmedExcludes() {
    // an explicitly requested directory is never silently skipped by an exclude that names it; an exclude written
    // with a trailing slash names a directory, and is compared without the slash
    const targetParts = path.relative(this.#cwd, this.#basePath).split(path.sep);
    return this.#configExcludes.filter((exclude) => !targetParts.includes(exclude.replace(/\/+$/, "")));
  }


  /**
   * Check one file and collect its findings.
   *
   * @param {string} filePath - Absolute path of the file.
   * @returns {Finding[]} The findings of the file.
   * @throws {SyntaxError} If the file is not JavaScript.
   */
  #analyze(filePath) {
    // the override keys are relative to the project root, or to the working directory without one
    const rootDir = this.#config.projectRoot ?? this.#cwd;
    const values = this.#config.resolveForFile(filePath, rootDir);
    values[JscfCli.KEY_PROJECT_ROOT] = this.#config.projectRoot;
    return FileAnalyzer.analyze(nodeFs.readFileSync(filePath, SourceTree.ENCODING), filePath, values);
  }


  /**
   * Print the findings of one file.
   *
   * @param {string} filePath - Absolute path of the file.
   * @param {readonly Finding[]} findings - Findings of the file.
   */
  #printFindings(filePath, findings) {
    const relPath = path.relative(this.#cwd, filePath);
    for (const finding of findings) {
      JscfCli.#print(`${relPath}:${finding.line}: note: [${finding.check}] ${finding.message}`);
    }
  }


  /**
   * Check the one file the command line names.
   *
   * @returns {number} Exit code of the run.
   */
  #runFile() {
    // an explicitly named file is checked; only with `--honor-excludes` do the untrimmed settings excludes apply
    const fromConfig = this.#request.isHonoringExcludes ? this.#configExcludes : this.#trimmedExcludes;
    if (SourceTree.isExcluded(this.#basePath, [ ...fromConfig, ...this.#request.excludes ])) {
      JscfCli.#print(JscfCli.MSG_SKIPPED);
      return JscfCli.EXIT_OK;
    }

    // Contract:
    // The run exits with status 1 only when the explicitly named single file is not JavaScript; the presence
    // or the number of findings never changes the exit status.

    // a file that does not parse is the one failure of the command
    /** @type {Finding[]} */
    let findings;
    try {
      findings = this.#analyze(this.#basePath);
    }
    // the syntax error is reported and ends the run
    catch (error) {
      // guard: anything but a syntax error is a defect of the checker and travels on
      if (!(error instanceof SyntaxError)) {
        throw error;
      }
      process.stderr.write(`[!] Syntax error in ${this.#basePath}: ${error.message}\n`);
      return JscfCli.EXIT_SYNTAX;
    }

    // the findings, then the summary line that closes every run
    this.#printFindings(this.#basePath, findings);
    JscfCli.#print(JscfCli.#summarize(findings.length, Number(findings.length > 0), 1));
    return JscfCli.EXIT_OK;
  }


  /**
   * Check every source file under the directory the command line names.
   *
   * @returns {number} Exit code of the run.
   */
  #runDirectory() {
    // Contract:
    // A file that is not JavaScript is reported to stderr and left out of the count; the walk goes on over the
    // rest of the tree.

    // findings are printed file by file, in the order the tree is walked
    const excludes = [ ...this.#trimmedExcludes, ...this.#request.excludes ];
    let fileCount = 0;
    let dirtyCount = 0;
    let findingCount = 0;
    for (const filePath of SourceTree.listFiles(this.#basePath, excludes)) {
      try {
        const findings = this.#analyze(filePath);
        fileCount += 1;
        dirtyCount += Number(findings.length > 0);
        findingCount += findings.length;
        this.#printFindings(filePath, findings);
      }
      // the syntax error is reported and the walk goes on
      catch (error) {
        // guard: anything but a syntax error is a defect of the checker and travels on
        if (!(error instanceof SyntaxError)) {
          throw error;
        }
        process.stderr.write(`[!] Syntax error in ${filePath}: ${error.message}\n`);
      }
    }

    // the summary line closes every run
    JscfCli.#print(JscfCli.#summarize(findingCount, dirtyCount, fileCount));
    return JscfCli.EXIT_OK;
  }


  /**
   * Run the command.
   *
   * Notes:
   *   - Prints the findings and the summary line to stdout, and syntax errors and the usage to stderr.
   *   - Reads the project settings and every checked file from disk; for a directory target, runs `git` as
   *     blocking subprocesses to list its files.
   *
   * @param {readonly string[]} args - Arguments after the script name.
   * @param {string} cwd - Directory the command runs in.
   * @returns {number} Exit code of the run.
   */
  static run(args, cwd) {
    try {
      const cli = new JscfCli(new CliRequest(args), cwd);
      return JscfCli.#isFile(cli.#basePath) ? cli.#runFile() : cli.#runDirectory();
    }
    // a command line that cannot be read is answered with the usage
    catch (error) {
      // guard: anything but a usage error is a defect of the checker and travels on
      if (!(error instanceof UsageError)) {
        throw error;
      }
      process.stderr.write(`${JscfCli.USAGE}\njscf.cjs: error: ${error.message}\n`);
      return JscfCli.EXIT_USAGE;
    }
  }
}


module.exports.UsageError = UsageError;
module.exports.CliRequest = CliRequest;
module.exports.JscfCli = JscfCli;
