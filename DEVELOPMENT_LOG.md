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

