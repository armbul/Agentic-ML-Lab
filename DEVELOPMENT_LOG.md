# Development log

## 2026-12-05: first working evaluation agent

Added a policy planner, durable SQLite runtime, POSIX single-conductor lock,
retry/idempotency contracts, persisted call budgets, conditional critic/repair,
allowlisted tools and a working caption-model evaluation example. Development
was AI-assisted. Informal names and comments follow the owner's code preference.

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
