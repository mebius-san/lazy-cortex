/**
 * Summary of the CPU profiles `node --cpu-prof` wrote, for the `prf` runner of the lazycortex-js plugin.
 *
 * Takes a directory and prints one table per `.cpuprofile` file in it: the functions with the largest total
 * time, costliest first. A directory without a profile, or a profile that cannot be read, ends the run with one
 * line on stderr and exit code 1.
 */

import { readdirSync, readFileSync } from "node:fs";
import * as path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";


// The file extension node gives a CPU profile.
const PROFILE_EXTENSION = ".cpuprofile";

// The scheme of the script addresses that name a file on disk.
const FILE_SCHEME = "file:";

// The name V8 gives the node every call tree hangs off.
const ROOT_NAME = "(root)";

// What stands for the name of a function that has none.
const ANONYMOUS_NAME = "(anonymous)";

// How many functions one table lists.
const TABLE_ROWS = 30;

// Microseconds, the unit of a profile, in the millisecond the times are told in.
const US_PER_MS = 1000;

// Digits after the decimal point of a printed time.
const MS_DIGITS = 1;

// Width of a time column.
const TIME_WIDTH = 10;

// What is told when the caller named no directory.
const NO_DIRECTORY_TEXT = "prf: name the directory that holds the profiles\n";

// What is told when the directory holds no profile.
const NO_PROFILE_TEXT = "prf: the program left no profile, so there is no summary\n";

// The exit code of a run that could print no summary.
const FAILURE_EXIT = 1;

/**
 * The place and the name of a function in a profile.
 *
 * @typedef {object} CallFrame
 * @property {string} functionName - Name of the function, empty for an anonymous one.
 * @property {string} url - Address or path of its script, empty for an entry of V8's own.
 * @property {number} lineNumber - Line of the function, counted from 0.
 * @property {number} columnNumber - Column of the function, counted from 0.
 */

/**
 * One node of the call tree.
 *
 * @typedef {object} ProfileNode
 * @property {number} id - Id the samples name the node by.
 * @property {CallFrame} callFrame - The function the node stands for.
 * @property {number[]} [children] - Ids of the nodes called from it.
 */

/**
 * A CPU profile as V8 writes it.
 *
 * @typedef {object} CpuProfile
 * @property {ProfileNode[]} nodes - The nodes of the call tree.
 * @property {number} endTime - End of the profile, in microseconds.
 * @property {number} startTime - Start of the profile, in microseconds.
 * @property {number[]} [samples] - Id of the node that was running at each sample.
 * @property {number[]} [timeDeltas] - Microseconds between each sample and the one before it.
 */

/**
 * The times of one function, in microseconds.
 *
 * @typedef {object} FunctionTimes
 * @property {CallFrame} frame - The function.
 * @property {number} total - Time with the functions it called.
 * @property {number} own - Time without them.
 */



// ----------------------------------------------------------------------------------------
/**
 * Times of one CPU profile, added up per function and told as a table.
 */
class ProfileSummary
{
  /**
   * The nodes of the call tree, by id.
   *
   * @type {Map<number, ProfileNode>}
   */
  #nodes;

  /**
   * The microseconds spent in each node itself, by id.
   *
   * @type {Map<number, number>}
   */
  #ownByNode;


  /**
   * Read the times of a profile.
   *
   * @param {CpuProfile} profile - Profile as V8 wrote it.
   */
  constructor(profile) {
    this.#nodes = new Map(profile.nodes.map((node) => [ node.id, node ]));
    this.#ownByNode = ProfileSummary.#readOwnTimes(profile);
  }


  /**
   * Tell the profile as a table.
   *
   * @returns {string[]} The header line, then one line for each of at most `TABLE_ROWS` functions with the largest
   *   total time, the largest first.
   */
  listLines() {
    // the costliest functions; the sort is stable, so equal times keep the order of the profile
    const costliest = this.#listFunctions()
      .toSorted((left, right) => right.total - left.total)
      .slice(0, TABLE_ROWS);

    // the names are padded to one width, so the locations line up
    const names = costliest.map(({ frame }) => frame.functionName || ANONYMOUS_NAME);
    const width = Math.max(0, ...names.map((name) => name.length));
    const rows = costliest.map(({ frame, total, own }, index) => {
      const times = `${ProfileSummary.#formatTime(total)}  ${ProfileSummary.#formatTime(own)}`;
      return `${times}  ${names[index].padEnd(width)}  ${ProfileSummary.#describeLocation(frame)}`.trimEnd();
    });
    return [ `${"total ms".padStart(TIME_WIDTH)}  ${"own ms".padStart(TIME_WIDTH)}  function`, ...rows ];
  }


  /**
   * Add up the times of every function of the call tree.
   *
   * @returns {FunctionTimes[]} One entry per function, the root of the tree left out.
   */
  #listFunctions() {
    // one function stands in the tree once per way it was reached, and its nodes are added into one entry
    /** @type {Map<string, FunctionTimes>} */
    const byFunction = new Map();

    // the walk keeps its own stack, since a recursive program makes a tree deeper than the call stack
    const called = new Set([ ...this.#nodes.values() ].flatMap((node) => node.children ?? []));
    /** @type {{ node: ProfileNode, callers: string[] }[]} */
    const pending = [ ...this.#nodes.values() ]
      .filter((node) => !called.has(node.id))
      .map((node) => ({ node, callers: [] }));
    for (let entry = pending.pop(); entry !== undefined; entry = pending.pop()) {
      const { node, callers } = entry;
      const own = this.#ownByNode.get(node.id) ?? 0;
      const key = ProfileSummary.#identify(node.callFrame);

      // the root stands for the whole program and is no function
      let active = callers;
      if (node.callFrame.functionName !== ROOT_NAME) {
        const times = byFunction.get(key) ?? { frame: node.callFrame, total: 0, own: 0 };
        byFunction.set(key, times);
        times.own += own;

        // a function that is already running up the stack counts this time once
        active = callers.includes(key) ? callers : [ ...callers, key ];
      }

      // the node's own time belongs to the total of every function running at that moment
      for (const running of active) {
        const times = byFunction.get(running);
        if (times !== undefined) {
          times.total += own;
        }
      }

      // the called nodes follow, with this function running above them
      for (const childId of node.children ?? []) {
        const child = this.#nodes.get(childId);
        if (child !== undefined) {
          pending.push({ node: child, callers: active });
        }
      }
    }
    return [ ...byFunction.values() ];
  }


  /**
   * Read how long each node itself was running.
   *
   * @param {CpuProfile} profile - Profile as V8 wrote it.
   * @returns {Map<number, number>} Microseconds by node id; a node without a sample is absent.
   */
  static #readOwnTimes(profile) {
    const samples = profile.samples ?? [];
    const deltas = profile.timeDeltas ?? [];
    /** @type {Map<number, number>} */
    const ownByNode = new Map();

    // a node runs from its sample to the next one, and the last one to the end of the profile
    let clock = profile.startTime;
    for (const [ index, nodeId ] of samples.entries()) {
      clock += deltas[index] ?? 0;
      const span = index + 1 < samples.length ? deltas[index + 1] ?? 0 : profile.endTime - clock;

      // V8 may write a sample out of order, and its negative time is no time
      ownByNode.set(nodeId, (ownByNode.get(nodeId) ?? 0) + Math.max(0, span));
    }
    return ownByNode;
  }


  /**
   * Name a function so that two functions never share the name.
   *
   * @param {CallFrame} frame - The function.
   * @returns {string} Its script, position and name.
   */
  static #identify(frame) {
    return `${frame.url}:${frame.lineNumber}:${frame.columnNumber}:${frame.functionName}`;
  }


  /**
   * Describe where a function is defined.
   *
   * @param {CallFrame} frame - The function.
   * @returns {string} The file and the line counted from 1, a file below the working directory relative to it;
   *   empty for an entry of V8's own.
   */
  static #describeLocation(frame) {
    // guard: an entry of V8's own, such as the garbage collector, has no script
    if (!frame.url) {
      return "";
    }

    // a module's script is named by address, a CommonJS one may be named by path
    const file = frame.url.startsWith(FILE_SCHEME) ? fileURLToPath(frame.url) : frame.url;
    const base = process.cwd() + path.sep;
    return `${file.startsWith(base) ? file.slice(base.length) : file}:${frame.lineNumber + 1}`;
  }


  /**
   * Format a time for its column.
   *
   * @param {number} microseconds - The time.
   * @returns {string} The time in milliseconds, padded to the width of the column.
   */
  static #formatTime(microseconds) {
    return (microseconds / US_PER_MS).toFixed(MS_DIGITS).padStart(TIME_WIDTH);
  }
}


/**
 * Print the summary of every profile in a directory.
 *
 * Notes:
 *   - Writes the tables to stdout, or one line naming the cause to stderr.
 *
 * @param {string | undefined} directory - Directory that holds the profiles, `undefined` when none was named.
 * @returns {number} The exit code: 0 when the summaries were printed, 1 when there was none to print or the
 *   profiles could not be read.
 */
function printSummaries(directory) {
  // guard: without a directory there is nothing to read
  if (!directory) {
    process.stderr.write(NO_DIRECTORY_TEXT);
    return FAILURE_EXIT;
  }

  // everything is read before anything is printed, so a broken profile leaves no half summary
  /** @type {string[]} */
  const blocks = [];
  try {
    const names = readdirSync(directory).filter((name) => name.endsWith(PROFILE_EXTENSION)).toSorted();
    for (const name of names) {
      /** @type {CpuProfile} */
      const profile = JSON.parse(readFileSync(path.join(directory, name), "utf8"));
      const title = `profile ${path.basename(name, PROFILE_EXTENSION)}`;
      blocks.push([ "", title, ...new ProfileSummary(profile).listLines(), "" ].join("\n"));
    }
  }
  catch (error) {
    process.stderr.write(`prf: cannot read the profiles in ${directory}: ${String(error)}\n`);
    return FAILURE_EXIT;
  }

  // guard: a program that ended without cleaning up leaves no profile
  if (blocks.length === 0) {
    process.stderr.write(NO_PROFILE_TEXT);
    return FAILURE_EXIT;
  }
  process.stdout.write(blocks.join(""));
  return 0;
}


process.exitCode = printSummaries(process.argv[2]);
