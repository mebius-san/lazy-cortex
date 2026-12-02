/**
 * Quiet reporter of a `node --test` run for the `tst` runner of the lazycortex-js plugin.
 *
 * Prints nothing while the tests pass, then every failure in full, one summary line of a fixed shape and the
 * slow tests. A run that executed no test is never reported green: it ends with exit code 5.
 */

import * as path from "node:path";
import process from "node:process";
import { inspect } from "node:util";

/**
 * @import { EventData } from "node:test"
 * @import { TestEvent } from "node:test/reporters"
 */


// Exit code of a run in which no test ran, the one pytest gives for "no tests collected".
const NO_TESTS_EXIT = 5;

// How deep an error object is printed.
const INSPECT_DEPTH = 6;

// Milliseconds in the second the durations are told in.
const MS_PER_SECOND = 1000;

// Digits after the decimal point of a duration told in seconds.
const SECONDS_DIGITS = 2;

// The test-runner event that carries what a test file wrote to stdout.
const EVENT_STDOUT = "test:stdout";

// The test-runner event that carries what a test file wrote to stderr.
const EVENT_STDERR = "test:stderr";

// The test-runner event of a passed test or suite.
const EVENT_PASS = "test:pass";

// The test-runner event of a failed test or suite.
const EVENT_FAIL = "test:fail";

// The runner's name for a `describe` block.
const TYPE_SUITE = "suite";

// The runner's name for a failure that only repeats the failure of a subtest.
const FAILURE_SUBTESTS = "subtestsFailed";

// The property of a runner error that names the kind of the failure.
const FAILURE_TYPE_KEY = "failureType";

// What stands for a file the runner did not name.
const UNKNOWN_FILE = "<unknown file>";

// What stands for the error of a failure that came with none.
const NO_ERROR_TEXT = "(no error reported)";

// A test that ran longer than this many milliseconds is listed as slow.
const SLOW_MS = 500;

/**
 * The counts of the summary line, in the order they are told.
 *
 * @type {readonly CountKey[]}
 */
const COUNT_ORDER = Object.freeze([ "failed", "passed", "skipped", "todo" ]);

/**
 * Name of one count of the summary line.
 *
 * @typedef {"failed" | "passed" | "skipped" | "todo"} CountKey
 */

/**
 * A finished test as the runner reports it, passed or failed.
 *
 * @typedef {EventData.TestPass | EventData.TestFail} FinishedTest
 */



// ----------------------------------------------------------------------------------------
/**
 * Tally of one `node --test` run, built from the runner's events and told as text.
 *
 * Only tests are counted. A suite is not a test, a test that failed only because a subtest failed is not listed
 * a second time, and a test file that defines no test and exits cleanly is not a test either; a file that
 * cannot be loaded or exits with a failure is one failed test.
 */
class TestRunReport
{
  // When the run started, in milliseconds since the epoch.
  #startedAt = Date.now();

  /**
   * How many tests ended in each way.
   *
   * @type {Record<CountKey, number>}
   */
  #counts = { failed: 0, passed: 0, skipped: 0, todo: 0 };

  /**
   * The failed tests, in the order the runner reported them.
   *
   * @type {EventData.TestFail[]}
   */
  #failures = [];

  /**
   * The tests that ran longer than the slow threshold.
   *
   * @type {FinishedTest[]}
   */
  #slowTests = [];

  /**
   * What each test file wrote to stdout and stderr, by the absolute path of the file.
   *
   * @type {Map<string, string>}
   */
  #outputByFile = new Map();


  /**
   * Whether the run executed at least one test.
   *
   * @type {boolean}
   */
  get hasTests() {
    return COUNT_ORDER.some((key) => this.#counts[key] > 0);
  }


  /**
   * Take one event of the run into the tally.
   *
   * @param {TestEvent} event - Event the runner emitted.
   */
  add(event) {
    // what a test file wrote is kept until the run is told, since it may arrive after the file's failure
    if (event.type === EVENT_STDOUT || event.type === EVENT_STDERR) {
      // the runner names the file relative to the working directory here and absolute in a result
      const file = path.resolve(event.data.file);
      this.#outputByFile.set(file, (this.#outputByFile.get(file) ?? "") + event.data.message);
    }
    else if (event.type === EVENT_PASS) {
      this.#addPass(event.data);
    }
    else if (event.type === EVENT_FAIL) {
      this.#addFail(event.data);
    }
  }


  /**
   * Tell the run as text.
   *
   * @yields {string} Every failure in full, the output of the files that carried one, the summary line, then
   *   one line per slow test, the slowest first.
   */
  *listLines() {
    // every failure in full
    for (const data of this.#failures) {
      yield TestRunReport.#describeFailure(data);
    }

    // then the output of the files that carried one
    const failedFiles = new Set(this.#failures.map((data) => path.resolve(data.file ?? "")));
    for (const file of failedFiles) {
      const output = this.#outputByFile.get(file);
      if (output) {
        yield `--- output of ${TestRunReport.#describeFile(file)} ---\n${output.replace(/\n?$/, "\n")}`;
      }
    }

    // the one line that sums the run up
    yield this.#describeSummary();

    // the slow tests, the slowest first; they are told and change nothing about the outcome
    const slowest = this.#slowTests.toSorted((left, right) => right.details.duration_ms - left.details.duration_ms);
    for (const data of slowest) {
      yield TestRunReport.#describeSlow(data);
    }
  }


  /**
   * Take a passed entry of the run into the tally.
   *
   * @param {EventData.TestPass} data - What the runner reported as passed.
   */
  #addPass(data) {
    // guard: a suite is not a test, and a test file that defines no test ran nothing
    if (data.details.type === TYPE_SUITE || TestRunReport.#isFileEntry(data)) {
      return;
    }

    // a slow test is listed whatever its outcome
    this.#noteDuration(data);

    // the runner reports a skipped test and a passing todo test as a pass
    if (data.todo !== undefined) {
      this.#counts.todo += 1;
    }
    else if (data.skip !== undefined) {
      this.#counts.skipped += 1;
    }
    else {
      this.#counts.passed += 1;
    }
  }


  /**
   * Take a failed entry of the run into the tally.
   *
   * @param {EventData.TestFail} data - What the runner reported as failed.
   */
  #addFail(data) {
    // guard: a suite is not a test
    if (data.details.type === TYPE_SUITE) {
      return;
    }

    // a test with subtests is timed with them, also when it failed only through one of them
    this.#noteDuration(data);

    // guard: a failure that only repeats a subtest's is listed with that subtest
    if (TestRunReport.#isEcho(data)) {
      return;
    }

    // a failing test marked todo is expected to fail and does not fail the run
    if (data.todo !== undefined) {
      this.#counts.todo += 1;
    }
    else if (data.skip !== undefined) {
      this.#counts.skipped += 1;
    }
    else {
      this.#counts.failed += 1;
      this.#failures.push(data);
    }
  }


  /**
   * Keep a finished test for the slow list when it ran longer than the threshold.
   *
   * @param {FinishedTest} data - Finished test.
   */
  #noteDuration(data) {
    if (data.details.duration_ms > SLOW_MS) {
      this.#slowTests.push(data);
    }
  }


  /**
   * Build the summary line.
   *
   * @returns {string} The non-zero counts in their fixed order, then the duration of the run; a run without a
   *   single test says so instead of a count.
   */
  #describeSummary() {
    // the counts that are not zero, each with its name
    const seconds = TestRunReport.#formatSeconds(Date.now() - this.#startedAt);
    const parts = COUNT_ORDER
      .filter((key) => this.#counts[key] > 0)
      .map((key) => `${this.#counts[key]} ${key}`);

    // guard: a run without a single test has no count to tell
    if (parts.length === 0) {
      return `no tests ran in ${seconds}s\n`;
    }
    return `${parts.join(", ")} in ${seconds}s\n`;
  }


  /**
   * Tell whether a passed entry stands for a whole test file instead of a test.
   *
   * @param {EventData.TestPass} data - What the runner reported as passed.
   * @returns {boolean} `true` for the entry the runner emits, under the file's own path as its name, for a
   *   test file that defined no test.
   */
  static #isFileEntry(data) {
    return data.file !== undefined && path.resolve(data.name) === path.resolve(data.file);
  }


  /**
   * Tell whether a failure only repeats the failure of a subtest that is listed on its own.
   *
   * @param {EventData.TestFail} data - What the runner reported as failed.
   * @returns {boolean} `true` when the runner names the failure as one of the subtests.
   */
  static #isEcho(data) {
    /** @type {EventData.Error | undefined} */
    const error = data.details.error;
    return error !== undefined && FAILURE_TYPE_KEY in error && error[FAILURE_TYPE_KEY] === FAILURE_SUBTESTS;
  }


  /**
   * Describe a test file as the operator reads it.
   *
   * @param {string | undefined} file - Path the runner named, or nothing when it named none.
   * @returns {string} The path relative to the working directory.
   */
  static #describeFile(file) {
    // guard: the runner named no file
    if (!file) {
      return UNKNOWN_FILE;
    }
    return path.relative(process.cwd(), file) || file;
  }


  /**
   * Describe where a finished test is defined.
   *
   * @param {FinishedTest} data - Finished test.
   * @returns {string} The file, the line and the column, joined by colons.
   */
  static #describeLocation(data) {
    return `${TestRunReport.#describeFile(data.file)}:${data.line ?? 0}:${data.column ?? 0}`;
  }


  /**
   * Format a duration for the operator.
   *
   * @param {number} milliseconds - Duration in milliseconds.
   * @returns {string} The duration in seconds, with two digits after the decimal point.
   */
  static #formatSeconds(milliseconds) {
    return (milliseconds / MS_PER_SECOND).toFixed(SECONDS_DIGITS);
  }


  /**
   * Describe one failure in full.
   *
   * @param {EventData.TestFail} data - Failed test.
   * @returns {string} The location and the name of the test, then the error it threw, indented.
   */
  static #describeFailure(data) {
    // the runner wraps what the test threw; the thrown error is what the operator needs
    /** @type {EventData.Error | undefined} */
    const error = data.details.error;
    const cause = error?.cause ?? error;
    const text = cause === undefined ? NO_ERROR_TEXT : inspect(cause, { colors: false, depth: INSPECT_DEPTH });
    return `FAILED ${TestRunReport.#describeLocation(data)} - ${data.name}\n${text.replace(/^/gm, "  ")}\n`;
  }


  /**
   * Describe one slow test.
   *
   * @param {FinishedTest} data - Finished test.
   * @returns {string} The duration, the location and the name of the test.
   */
  static #describeSlow(data) {
    const seconds = TestRunReport.#formatSeconds(data.details.duration_ms);
    return `SLOW ${seconds}s ${TestRunReport.#describeLocation(data)} - ${data.name}\n`;
  }
}


/**
 * Report a `node --test` run.
 *
 * Notes:
 *   - Sets the exit code of the process to 5 when the run executed no test.
 *
 * @param {AsyncIterable<TestEvent>} source - Events of the run, as the test runner emits them.
 * @yields {string} The text to print, once the whole run was read.
 */
// waiver: `node --test` loads a custom reporter from the default export of its module and accepts no named one
// eslint-disable-next-line no-restricted-exports
export default async function *listReportLinesAsync(source) {
  // every event is read before anything is printed: the output of a file may arrive after its failure
  const report = new TestRunReport();
  for await (const event of source) {
    report.add(event);
  }

  // a run without a single test is never green
  if (!report.hasTests) {
    process.exitCode = NO_TESTS_EXIT;
  }
  yield *report.listLines();
}
