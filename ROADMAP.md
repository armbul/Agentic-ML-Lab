# Roadmap

1. Implemented: durable DAG execution, retries, guarded critic/repair flow,
   persisted call budget, replay-safe tool contracts and real caption evaluation.
2. Implemented: checkpoint artifact revalidation plus typed evaluator and critic
   schemas with cross-field metric checks. Next: capability manifests.
3. Bounded subprocess workers with timeouts, then concurrency for independent nodes.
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

