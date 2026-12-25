/**
 * Preload that makes a test run or a profiling run yield the CPU to the rest of the machine.
 *
 * The `tst` runner preloads it with `--import`, so it runs in the test-runner process and in every test-file
 * process the runner spawns; the `prf` runner preloads it into the profiled program. Each of them lowers its own
 * scheduling priority to the below-normal level: a niceness of 10 on POSIX, the below-normal priority class on
 * Windows. The priority is only ever lowered, and to a fixed target: a process that already runs at or below it is
 * left unchanged, and a refusal by the system never fails the run.
 */

import { constants, getPriority, setPriority } from "node:os";


// a larger number is a lower priority; only the way down is taken
try {
  if (getPriority() < constants.priority.PRIORITY_BELOW_NORMAL) {
    setPriority(constants.priority.PRIORITY_BELOW_NORMAL);
  }
}
// waiver: lowering the priority is best-effort — a refusal by the system must never fail the run,
// so the error is dropped on purpose
catch {
  // the run goes on at the priority it has
}
