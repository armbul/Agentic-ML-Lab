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
