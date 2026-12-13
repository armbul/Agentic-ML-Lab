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
`fcntl` lock. It does not cap memory, CPU percentage, pipe payload size or files,
and it does not recursively supervise processes a tool might create. Terminating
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
