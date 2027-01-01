# Timeout-bounded tool workers

## Problem

Capability labels describe intended effects, but an in-process callback could run
forever or crash the conductor. The runtime now supports a timeout on each tool
and moves timed tools into a child process.

## Current behaviour

Set `Tool(timeout_seconds=...)` to a positive integer or float. The POSIX runtime
forks one child for that call, sends its JSON-compatible result through a one-way
pipe, and waits up to the declared timeout. If time expires, the parent terminates
and joins the worker, records `TimeoutError`, consumes the already-reserved call
budget and follows the existing retry limit. Invalid Boolean, zero and negative
timeouts are rejected before a run begins.

The timeout value is part of the durable plan fingerprint. Changing it requires
a new run directory. The working caption workflow uses 15 seconds for training,
10 for evaluation and 2 for critic/final steps. Its pause, resume, validation and
five-call repair behaviour remain unchanged.

## Tests and working result

One test returns the child process ID and confirms it differs from the conductor.
Another gives a 500 ms callback a 30 ms limit, confirms terminal failure and one
charged call, and checks the parent returns well before the callback would finish.
The full synthetic workflow still completed in five calls. All 18 tests passed.

## Limits

This implementation requires POSIX `fork`, already consistent with the runtime's
`fcntl` lock. It does not cap memory, CPU percentage or child processes. The file
ceiling described below is per file, not total output. Terminating
a worker during an external side effect cannot roll that effect back, so tools
must remain replay-safe. Next add a declared working directory and resource limits.

## Declared working directory and result ceiling

Timed tools can now declare an existing absolute `working_directory`. The child
changes into that directory before invoking the callback. The declaration is
validated before the run and included in the durable fingerprint. The working
caption example gives every tool its output directory, so relative files land
beside that run rather than wherever the conductor happened to start.

`max_result_bytes` limits the canonical JSON result before it crosses the worker
pipe. It defaults to 1,000,000 bytes, must be a positive integer and also applies
to untimed tools. Oversized results become ordinary failed attempts and consume
the reserved call. Tests verify a worker creates a relative file in its declared
directory and that a 200-character payload is rejected under a 40-byte ceiling.

The full bounded workflow still completed in five calls and all 21 tests passed.
Changing either setting invalidates an old run fingerprint. A working directory
is organization, not filesystem containment: callbacks can still use absolute
paths or `..`. Proper confinement and operating-system memory limits remain next.

## Per-file write ceiling

`file_size_limit_bytes` applies the POSIX `RLIMIT_FSIZE` ceiling inside a timed
worker before its callback begins. The value must be a positive integer and a
timeout is required so the callback runs in the child. An oversized regular-file
write raises a worker error or ends the child with `SIGXFSZ`. Either path becomes
a failed attempt, consumes its reserved call and blocks dependents under the
existing DAG rules. The declaration is included in the durable fingerprint.

The working caption workflow gives every tool a 5,000,000-byte per-file ceiling.
It still completed train, short evaluation, critique, repair and final verification
in five calls. The repaired evaluation completed and exactly matched all three
synthetic test captions for greedy and beam decoding. All 24 tests passed.

Tests also give a worker a 1,024-byte ceiling. A 512-byte file succeeds, while a
4,096-byte write fails and charges one call. This is an individual regular-file
limit, not a directory quota. A callback can still create many small files, read
other paths, use sockets, allocate memory or spawn processes. The declared working
directory is still not a filesystem sandbox. Next add memory and open-file limits,
then evaluate bounded independent-node workers.

## Reading worker results before joining

The conductor previously waited for the child to exit before reading the result pipe. A large valid reply could fill the pipe, block the worker and trigger a timeout. The conductor now reads the reply before joining, using the configured deadline for readiness and exit waits. The callback remains trusted local code. The JSON size ceiling still applies, and failed workers are cleaned up. Run the README workflow or `python -m unittest test_lab.AgenticTests.test_worker_drains_result_larger_than_pipe_buffer` after installing the caption dependency. The regression example transferred 250,000 text bytes in one charged call. All 25 tests passed. Next add open-file ceilings.

## Bound worker file descriptors

Set `Tool(callback, timeout_seconds=2, open_file_limit=64)` to apply POSIX `RLIMIT_NOFILE` in the worker before invoking the callback. The child caps the requested limit at the inherited hard limit. The setting changes the run fingerprint only when supplied. The limit applies to descriptor allocation, and inherited descriptors remain open. Run `python -m unittest test_lab.AgenticTests.test_worker_open_file_ceiling_is_enforced_in_child_only` after installing the caption dependency. The synthetic `/dev/null` example reached `EMFILE` under a ceiling of 64, and the parent retained its original limits. All 26 tests passed. Next evaluate worker memory limits with the caption dependency loaded.

## Validate deadlines before launching workers

The parent passes the timeout to POSIX polling. Nonfinite values and deadlines above 2,147,483.647 seconds now fail during tool registration, before the run database or worker is created. A two-second timeout remains a normal input. Run `python -m unittest test_lab.AgenticTests.test_invalid_poll_deadlines_never_start_a_run` with the caption dependency installed. The regression rejected NaN, infinity and two oversized numbers without creating the database. All 27 tests passed. Next evaluate worker memory limits with the caption dependency loaded.

## Cap worker virtual address space

A timed tool can opt in with `address_space_limit_bytes=67108864`. The child applies POSIX `RLIMIT_AS` before invoking the callback and respects stricter inherited limits. Explicit limits enter the run fingerprint. Linux tests alongside the caption dependency confirmed a 128 MiB memory mapping failed with `ENOMEM` under the 64 MiB ceiling, consumed one call and left the parent limit intact. Run `python -m unittest test_lab.AgenticTests.test_address_space_ceiling_rejects_large_mapping_in_worker`. All 28 tests passed. Virtual address space includes inherited mappings and differs from resident memory. Next measure a practical ceiling for a complete caption evaluation.

## Apply a memory ceiling to the caption workflow

With the caption dependency installed, pass `--address-space-limit-bytes 4294967296` to the documented CLI example and choose a fresh output directory. The option applies the same virtual address-space ceiling to every timed tool in the plan. The full synthetic workflow completed in five calls with that ceiling, and reopening its run with a different ceiling was rejected. All 29 tests passed. Four GiB was a tested setting on this host and is an address-space ceiling, so it gives no estimate of resident memory or a portable minimum. Next record inherited mappings and measure practical limits on another host.

## Keep inherited worker ceilings intact

A timed worker now picks the smallest finite ceiling from the requested value and the inherited soft and hard limits. It uses the same rule for descriptor count, file size and address space. The regression simulates inherited file and descriptor soft ceilings of 8,192 bytes and 32 descriptors. A forked worker requested 32,768 bytes and 48 descriptors and received the original stricter ceilings. Run `python -m unittest test_lab.AgenticTests.test_child_file_limits_cannot_raise_inherited_soft_ceilings`. All 30 tests passed. Requests now only tighten OS limits, and the actual budget depends on the parent process. Next record effective limits in workflow diagnostics.

## Return canonical JSON from timed workers

Timed workers already serialize outputs to enforce a JSON byte ceiling. They now send that same JSON string inside the process pipe message, and the parent decodes it before validation. This fixes a failure for JSON-compatible values whose Python class cannot be pickled. The pipe still carries a multiprocessing envelope. Run `python -m unittest test_lab.AgenticTests.test_worker_returns_json_even_for_unpicklable_dict_subclass` after dependency setup. A local dict subclass returned `{"ok": true}` in one call and all 31 tests passed. Next report effective resource ceilings in workflow diagnostics.

## Record effective worker limits in success receipts

A timed worker sends its applied limits alongside the canonical JSON result. The runtime records them in `effective_worker_limits` on the SQLite success event and keeps tool outputs and validators independent of this metadata. The regression simulated inherited ceilings and confirmed the receipt reports 8,192 bytes and 32 descriptors. Run `python -m unittest test_lab.AgenticTests.test_child_file_limits_cannot_raise_inherited_soft_ceilings`. All 31 tests passed. Only explicitly configured limits appear, and failed or untimed calls carry no limit receipt. Next extend diagnostics to failed worker attempts.

## Record applied limits on worker exceptions

The exception reply now carries the limits applied before the failure. Retry and failed events store those limits without changing the tool result or exception text. The synthetic failure recorded a 4,096-byte file ceiling. Run `python -m unittest test_lab.AgenticTests.test_failed_worker_reports_applied_limit`; all 32 tests passed. Workers killed before sending a reply still have no confirmed limit metadata. Next examine timeout diagnostics.

## Record configured deadlines on worker timeouts

Timed calls now record `worker_timeout_seconds` in failed or retry events when the parent deadline expires. The regression stops a sleeping callback and records a 0.03-second deadline. Run `python -m unittest test_lab.AgenticTests.test_bounded_worker_timeout_is_terminal_and_counted` after dependency setup. All 32 tests passed. The event records parent configuration and gives no confirmation of limits applied by a child that could not report them. Next distinguish waiting for results from waiting for worker exit.

## Distinguish worker timeout phases

A parent timeout now records `worker_timeout_phase` as `await_result` when polling expires or `await_exit` when the reply path has finished but the process has not exited. The sleeping callback regression recorded `await_result` with a 0.03-second deadline and one charged call. Reproduce with `python -m unittest test_lab.AgenticTests.test_bounded_worker_timeout_is_terminal_and_counted` after dependency setup. All 32 tests passed. This diagnostic does not confirm limits applied by an unresponsive worker. Next test the post-reply exit path explicitly.

## Preserve worker limits when exit times out

If a worker sends a reply and then fails to exit on time, the failed event keeps the resource limits confirmed in that reply. The run still charges the attempt and discards its result. Reproduce with `python -m unittest test_lab.AgenticTests.test_worker_that_replies_but_does_not_exit_is_charged`. The synthetic worker recorded await_exit and the 4,096-byte ceiling after one call. All 33 tests passed. Timeouts before any reply still have no applied-limit receipt. Next cover retries after an exit timeout.

## Identify timed-out attempts in retry events

Timeout receipts now store the one-based worker attempt number. The synthetic regression lets attempt one reply and then linger past the exit deadline, and lets attempt two complete. It recorded attempt one as await_exit and charged two calls in total. Run `python -m unittest test_lab.AgenticTests.test_exit_timeout_retry_records_attempt_and_can_succeed` after setup. All 34 tests passed. The regression exercises an injected worker delay. Next test budget exhaustion across repeated exit timeouts.

## Record remaining budget after worker timeouts

Timeout events include the remaining global budget after charging the current attempt. Run `python -m unittest test_lab.AgenticTests.test_repeated_exit_timeouts_exhaust_budget_without_extra_call` after setup. Two synthetic post-reply exit timeouts recorded budgets of one and zero and stopped with budget_exhausted, with the third permitted attempt unused. All 35 tests passed. Next check pause and resume across exhausted runs.

## Expose persisted budget in run summaries

Run summaries now include remaining_call_budget calculated from the persisted call count, including on reopen. Run `python -m unittest test_lab.AgenticTests.test_repeated_exit_timeouts_exhaust_budget_without_extra_call` after setup. Reopening the synthetic exhausted run returned the same events and zero remaining calls, with no third attempt. All 35 tests passed. Next exercise pause and resume with one remaining call.

## Configure the workflow call budget

The example CLI accepts `--budget 5` in a fresh run directory. Keep the same budget when resuming, because it is part of the persisted plan fingerprint. Run first with `--slice-calls 4`, then without the slice option. The synthetic integration paused with one remaining call, completed on call five, and launched no extra tool on reopen. All 35 tests passed. Next test exhaustion with a budget below the workflow requirement.
