# Tool capability manifests

## Problem

An allowlisted tool name says which callback runs, but it does not describe the
kind of effect that callback expects. A training function and a pure critic were
previously indistinguishable to the runtime even though one writes a checkpoint.

## Current behaviour

`Tool(capabilities=(...))` declares nonempty string labels. `Runtime` receives an
explicit `allowed_capabilities` tuple before it creates a run database or calls a
tool. Every capability requested by every planned tool must be granted. A denied
capability raises `PermissionError` during construction, before callbacks run.
Lists, duplicates, empty labels and non-string labels are rejected.

The example uses four labels:

- `model:compute` for training and evaluation
- `artifact:write` for checkpoint creation
- `artifact:read` for checkpoint evaluation
- `analysis:compute` for critique and final verification

Capability declarations and grants are included in the durable plan fingerprint.
Changing either requires a new output directory instead of silently resuming an
old database under different authority.

## Reproduce

Run the normal example and tests from the README. The five-call synthetic workflow
receives exactly the four labels above. The denial test registers a writer without
granting `artifact:write`, observes a construction error and confirms the callback
list remains empty. A second test proves that changing the manifest invalidates a
stored run fingerprint.

## Limits

These labels are runtime policy metadata, not an operating-system sandbox. A
mislabelled callback can still use whatever permissions the Python process has.
The current runner also executes callbacks in-process. Bounded subprocess workers
should enforce filesystem and time limits independently of these declarations.

Timed child-process execution is now available for POSIX tools. See
[BOUNDED_WORKERS.md](BOUNDED_WORKERS.md). Capability labels and timeouts remain
separate controls.
