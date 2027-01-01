# Development log

## 2026-12-05: first working evaluation agent

Added a policy planner, durable SQLite runtime, POSIX single-conductor lock,
retry/idempotency contracts, persisted call budgets, conditional critic/repair,
allowlisted tools and a working caption-model evaluation example. Informal names and comments follow the owner's code preference.

The runnable example completed five tool calls, repairing 0/3 complete outputs
for each decoder to 3/3 while retaining the same checkpoint SHA. Nine runtime
tests cover crash recovery, retries, budgets, guards, graph validation, replay
contracts, immutable plans and actual pause/resume integration. No language-model
planner or general action agent is claimed. Next: typed outputs and revalidation
of cached artifacts, followed by bounded workers and local model planning.

The public standalone repository distributes the tested runtime and adapter as
lab.py, with a pinned caption-tool dependency and nine passing standalone tests.
The owner explicitly authorized Public visibility. Next development belongs in
armbul/Agentic-ML-Lab; the earlier caption-repo copy is a historical incubator.

## 2026-12-09

Added opt-in output validators and revalidation of the stored training checkpoint receipt. The synthetic demo completed in five calls. All 11 tests passed, including modified and missing artifact rejection. Next add evaluator and critic contracts.

## 2026-12-11: evaluator and critic contracts

Added strict contracts for evaluation receipts, decoder metric rows and critic
decisions. The evaluator checks exact fields, SHA format, positive decode caps,
nonnegative integer counts and relationships between records, completion and
exact matches. The critic requires a real Boolean and a nonempty reason. Cached
results receive the same checks before any resumed tool call.

The real synthetic train, short-evaluate, critique, repair and verify example
still completes in five calls. All 13 standalone tests passed. New cases reject
Boolean metric counts, inconsistent completion totals and vague critic output.
Next add capability manifests before introducing bounded workers.

## 2026-12-12: tool capability manifests

Added immutable capability tuples to tool contracts and explicit capability
grants to each runtime. Construction rejects malformed declarations and any tool
whose requested labels are not granted, before creating state or invoking its
callback. Manifests and grants now participate in the durable plan fingerprint.

The synthetic workflow declares model compute, artifact read/write and analysis
compute, and still finishes training, short evaluation, critique, repair and final
verification in five calls. All 15 tests passed, including denial-before-callback
and manifest-change fingerprint rejection. Labels do not sandbox Python code, so
the next step is a bounded subprocess worker with independent time and file limits.

## 2026-12-13: timeout-bounded workers

Added optional positive per-tool timeouts. Timed callbacks execute in forked child
processes, return JSON-compatible results through a one-way pipe, and are terminated
and joined when their deadline expires. Timeout failures consume the reserved call
and follow normal retry rules. Timeout declarations participate in the run
fingerprint.

Tests confirm successful work uses a different process, a 500 ms callback is cut
off at a 30 ms limit, the failed call is charged once, and invalid timeouts are
rejected. The full synthetic workflow completed in five calls with bounded tools.
All 18 tests passed. This POSIX implementation does not yet cap memory, filesystem
access, child processes or side effects. Next add declared working directories and
resource ceilings.

## 2026-12-14: worker directories and result ceilings

Added validated absolute working-directory declarations and positive canonical
JSON result limits to tool contracts. Timed children change directory before the
callback and reject oversized results before pipe transfer. Both settings are
part of the durable fingerprint, and the result limit also covers untimed tools.

Tests confirm a relative artifact lands in the declared directory, invalid or
missing directories fail before execution, and a 200-character result fails a
40-byte limit. The full caption workflow still completed in five calls. All 21
tests passed. This narrows accidents and pipe pressure but does not prevent tools
from accessing other paths. Next add operating-system resource and filesystem
confinement before parallel workers.

## 2026-12-15: worker file-size ceilings

Added an optional positive `file_size_limit_bytes` contract for timed tools. The
child applies POSIX `RLIMIT_FSIZE` before the callback. A Python file-write error
or `SIGXFSZ` exit is recorded as a normal failed attempt, with the call already
charged. The limit is fingerprinted, so changing it requires a new run database.

A 512-byte synthetic artifact succeeded under a 1,024-byte ceiling. A requested
4,096-byte artifact failed under the same ceiling and consumed one call. The real
caption workflow completed its five calls with a 5,000,000-byte limit on every
tool, repairing both decoders from 0/3 to 3/3 completed and exact test captions.
All 24 tests passed. The limit applies per file, not per directory, and does not
confine reads, paths, memory, networks or child processes. Next add memory and
open-file limits before bounded independent-node concurrency.

## 2026-12-16: Reading worker results before joining

The conductor previously waited for the child to exit before reading the result pipe. A large valid reply could fill the pipe, block the worker and trigger a timeout. The conductor now reads the reply before joining, using the configured deadline for readiness and exit waits. The callback remains trusted local code. The JSON size ceiling still applies, and failed workers are cleaned up. Run the README workflow or `python -m unittest test_lab.AgenticTests.test_worker_drains_result_larger_than_pipe_buffer` after installing the caption dependency. The regression example transferred 250,000 text bytes in one charged call. All 25 tests passed. Next add open-file ceilings.

## 2026-12-17 Bound worker file descriptors

Set `Tool(callback, timeout_seconds=2, open_file_limit=64)` to apply POSIX `RLIMIT_NOFILE` in the worker before invoking the callback. The child caps the requested limit at the inherited hard limit. The setting changes the run fingerprint only when supplied. The limit applies to descriptor allocation, and inherited descriptors remain open. Run `python -m unittest test_lab.AgenticTests.test_worker_open_file_ceiling_is_enforced_in_child_only` after installing the caption dependency. The synthetic `/dev/null` example reached `EMFILE` under a ceiling of 64, and the parent retained its original limits. All 26 tests passed. Next evaluate worker memory limits with the caption dependency loaded.

## 2026-12-18 Validate deadlines before launching workers

The parent passes the timeout to POSIX polling. Nonfinite values and deadlines above 2,147,483.647 seconds now fail during tool registration, before the run database or worker is created. A two-second timeout remains a normal input. Run `python -m unittest test_lab.AgenticTests.test_invalid_poll_deadlines_never_start_a_run` with the caption dependency installed. The regression rejected NaN, infinity and two oversized numbers without creating the database. All 27 tests passed. Next evaluate worker memory limits with the caption dependency loaded.

## 2026-12-19 Cap worker virtual address space

A timed tool can opt in with `address_space_limit_bytes=67108864`. The child applies POSIX `RLIMIT_AS` before invoking the callback and respects stricter inherited limits. Explicit limits enter the run fingerprint. Linux tests alongside the caption dependency confirmed a 128 MiB memory mapping failed with `ENOMEM` under the 64 MiB ceiling, consumed one call and left the parent limit intact. Run `python -m unittest test_lab.AgenticTests.test_address_space_ceiling_rejects_large_mapping_in_worker`. All 28 tests passed. Virtual address space includes inherited mappings and differs from resident memory. Next measure a practical ceiling for a complete caption evaluation.

## 2026-12-20 Apply a memory ceiling to the caption workflow

With the caption dependency installed, pass `--address-space-limit-bytes 4294967296` to the documented CLI example and choose a fresh output directory. The option applies the same virtual address-space ceiling to every timed tool in the plan. The full synthetic workflow completed in five calls with that ceiling, and reopening its run with a different ceiling was rejected. All 29 tests passed. Four GiB was a tested setting on this host and is an address-space ceiling, so it gives no estimate of resident memory or a portable minimum. Next record inherited mappings and measure practical limits on another host.

## 2026-12-21 Keep inherited worker ceilings intact

A timed worker now picks the smallest finite ceiling from the requested value and the inherited soft and hard limits. It uses the same rule for descriptor count, file size and address space. The regression simulates inherited file and descriptor soft ceilings of 8,192 bytes and 32 descriptors. A forked worker requested 32,768 bytes and 48 descriptors and received the original stricter ceilings. Run `python -m unittest test_lab.AgenticTests.test_child_file_limits_cannot_raise_inherited_soft_ceilings`. All 30 tests passed. Requests now only tighten OS limits, and the actual budget depends on the parent process. Next record effective limits in workflow diagnostics.

## 2026-12-22 Return canonical JSON from timed workers

Timed workers already serialize outputs to enforce a JSON byte ceiling. They now send that same JSON string inside the process pipe message, and the parent decodes it before validation. This fixes a failure for JSON-compatible values whose Python class cannot be pickled. The pipe still carries a multiprocessing envelope. Run `python -m unittest test_lab.AgenticTests.test_worker_returns_json_even_for_unpicklable_dict_subclass` after dependency setup. A local dict subclass returned `{"ok": true}` in one call and all 31 tests passed. Next report effective resource ceilings in workflow diagnostics.

## 2026-12-23 Record effective worker limits in success receipts

A timed worker sends its applied limits alongside the canonical JSON result. The runtime records them in `effective_worker_limits` on the SQLite success event and keeps tool outputs and validators independent of this metadata. The regression simulated inherited ceilings and confirmed the receipt reports 8,192 bytes and 32 descriptors. Run `python -m unittest test_lab.AgenticTests.test_child_file_limits_cannot_raise_inherited_soft_ceilings`. All 31 tests passed. Only explicitly configured limits appear, and failed or untimed calls carry no limit receipt. Next extend diagnostics to failed worker attempts.

## 2026-12-24 Record applied limits on worker exceptions

The exception reply now carries the limits applied before the failure. Retry and failed events store those limits without changing the tool result or exception text. The synthetic failure recorded a 4,096-byte file ceiling. Run `python -m unittest test_lab.AgenticTests.test_failed_worker_reports_applied_limit`; all 32 tests passed. Workers killed before sending a reply still have no confirmed limit metadata. Next examine timeout diagnostics.

## 2026-12-27 Record configured deadlines on worker timeouts

Timed calls now record `worker_timeout_seconds` in failed or retry events when the parent deadline expires. The regression stops a sleeping callback and records a 0.03-second deadline. Run `python -m unittest test_lab.AgenticTests.test_bounded_worker_timeout_is_terminal_and_counted` after dependency setup. All 32 tests passed. The event records parent configuration and gives no confirmation of limits applied by a child that could not report them. Next distinguish waiting for results from waiting for worker exit.

## 2026-12-28 Distinguish worker timeout phases

A parent timeout now records `worker_timeout_phase` as `await_result` when polling expires or `await_exit` when the reply path has finished but the process has not exited. The sleeping callback regression recorded `await_result` with a 0.03-second deadline and one charged call. Reproduce with `python -m unittest test_lab.AgenticTests.test_bounded_worker_timeout_is_terminal_and_counted` after dependency setup. All 32 tests passed. This diagnostic does not confirm limits applied by an unresponsive worker. Next test the post-reply exit path explicitly.

## 2026-12-29 Preserve worker limits when exit times out

If a worker sends a reply and then fails to exit on time, the failed event keeps the resource limits confirmed in that reply. The run still charges the attempt and discards its result. Reproduce with `python -m unittest test_lab.AgenticTests.test_worker_that_replies_but_does_not_exit_is_charged`. The synthetic worker recorded await_exit and the 4,096-byte ceiling after one call. All 33 tests passed. Timeouts before any reply still have no applied-limit receipt. Next cover retries after an exit timeout.

## 2026-12-30 Identify timed-out attempts in retry events

Timeout receipts now store the one-based worker attempt number. The synthetic regression lets attempt one reply and then linger past the exit deadline, and lets attempt two complete. It recorded attempt one as await_exit and charged two calls in total. Run `python -m unittest test_lab.AgenticTests.test_exit_timeout_retry_records_attempt_and_can_succeed` after setup. All 34 tests passed. The regression exercises an injected worker delay. Next test budget exhaustion across repeated exit timeouts.

## 2026-12-31 Record remaining budget after worker timeouts

Timeout events include the remaining global budget after charging the current attempt. Run `python -m unittest test_lab.AgenticTests.test_repeated_exit_timeouts_exhaust_budget_without_extra_call` after setup. Two synthetic post-reply exit timeouts recorded budgets of one and zero and stopped with budget_exhausted, with the third permitted attempt unused. All 35 tests passed. Next check pause and resume across exhausted runs.

## 2027-01-01 Expose persisted budget in run summaries

Run summaries now include remaining_call_budget calculated from the persisted call count, including on reopen. Run `python -m unittest test_lab.AgenticTests.test_repeated_exit_timeouts_exhaust_budget_without_extra_call` after setup. Reopening the synthetic exhausted run returned the same events and zero remaining calls, with no third attempt. All 35 tests passed. Next exercise pause and resume with one remaining call.

## 2027-01-02 Configure the workflow call budget

The example CLI accepts `--budget 5` in a fresh run directory. Keep the same budget when resuming, because it is part of the persisted plan fingerprint. Run first with `--slice-calls 4`, then without the slice option. The synthetic integration paused with one remaining call, completed on call five, and launched no extra tool on reopen. All 35 tests passed. Next test exhaustion with a budget below the workflow requirement.

