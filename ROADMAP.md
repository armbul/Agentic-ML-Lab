# Roadmap

1. Implemented: durable DAG execution, retries, guarded critic/repair flow,
   persisted call budget, replay-safe tool contracts and real caption evaluation.
2. Implemented: checkpoint artifact revalidation plus typed evaluator and critic
   schemas with cross-field metric checks and deny-before-call capability
   manifests and timeout-bounded POSIX subprocess workers.
3. Implemented: declared worker directories, bounded result payloads and a POSIX
   per-file write ceiling. Next: memory/open-file limits and stronger filesystem
   confinement, then independent-node concurrency.
4. Pluggable local model planner producing validated plans; reject unknown actions.
5. Critic evaluation suite with corrupted outputs, injection attempts, misleading
   evidence and explicit goal-success/error metrics.
6. Experiment memory, controlled retrieval, provenance chains and report generation.
7. Optional human review for selected effectful actions. No automatic paid services.

This is a long-term system roadmap. Unimplemented items are not available features.

December 9 update. Added opt-in output validators and revalidation of the stored training checkpoint receipt. The synthetic demo completed in five calls. All 11 tests passed, including modified and missing artifact rejection. Next add evaluator and critic contracts.

December 11 update. Added exact evaluator and critic schemas. Boolean values no
longer pass as integer metrics, completion totals must match record totals, and
critic decisions require explicit Booleans with reasons. All 13 tests passed.

December 12 update. Added declared tool capabilities, explicit runtime grants and
fingerprinting of both. Denied tools are rejected before callbacks run. All 15
tests passed and the real workflow still completed in five calls. These labels
are policy metadata, not an OS sandbox. Next add bounded subprocess workers.

December 13 update. Added per-tool timeouts with forked workers, one-way result
pipes, termination and charged failures. All 18 tests passed and the real workflow
still completed in five calls. Memory and filesystem limits remain pending.

December 14 update. Workers now enter validated absolute run directories and cap
canonical JSON result bytes before pipe transfer. All 21 tests passed and the
five-call example completed. Working directories are not filesystem sandboxes.

December 15 update. Timed workers can now declare a positive `RLIMIT_FSIZE`
ceiling. Tests confirmed 512 bytes succeeds under a 1,024-byte limit and a
4,096-byte write fails with one charged call. All 24 tests passed and the full
five-call workflow completed under 5,000,000-byte per-file limits. This is not a
directory quota or filesystem sandbox.

December 16 update. Reading worker results before joining. See [the feature guide](BOUNDED_WORKERS.md) for verification and next steps.

December 17 update. Bound worker file descriptors. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 18 update. Validate deadlines before launching workers. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 19 update. Cap worker virtual address space. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 20 update. Apply a memory ceiling to the caption workflow. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 21 update. Keep inherited worker ceilings intact. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 22 update. Return canonical JSON from timed workers. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 23 update. Record effective worker limits in success receipts. See [the feature guide](BOUNDED_WORKERS.md) for results and next steps.

December 24 update. Record applied limits on worker exceptions. See [the guide](BOUNDED_WORKERS.md) for results and next steps.

December 27 update. See [record configured deadlines on worker timeouts](BOUNDED_WORKERS.md).

December 28 update. See [distinguish worker timeout phases](BOUNDED_WORKERS.md).

December 29 update. See [preserve worker limits when exit times out](BOUNDED_WORKERS.md).

December 30 update. See [identify timed-out attempts in retry events](BOUNDED_WORKERS.md).

December 31 update. See [record remaining budget after worker timeouts](BOUNDED_WORKERS.md).

January 1 update. See [expose persisted budget in run summaries](BOUNDED_WORKERS.md).

January 2 update. See [configure the workflow call budget](BOUNDED_WORKERS.md).

