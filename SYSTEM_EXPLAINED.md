# How the evaluation agent works

## Goal and actual example

The current planner takes a hash-pinned caption dataset and a local output path,
then constructs five steps: train, short evaluation, critic, conditional repair,
and final verification. The goal is a completed decoding comparison, not maximum
caption accuracy. The policy deliberately begins with a two-token cap so the
repair branch can be exercised reproducibly.

The train tool fits the existing flat CaptionRNN on six authored RGB-square
training images for 100 updates, seed 7. It writes a local checkpoint atomically
and returns its SHA-256. Both evaluation tools check that exact checkpoint hash
and the dataset provenance before accepting a result. The first evaluation's
short token cap truncates all three test records. The critic observes the metrics
and sets a strict boolean `needs_repair`. Repair evaluates the same checkpoint
with an eight-token cap. Final verification rejects any remaining truncation.
No tool retrains against the test labels or changes model weights during repair.

The executed fixture completed all five calls. Initial greedy/beam completion
was 0/3 for each. After repair, both completed and exactly matched 3/3 captions,
with zero repeated unigrams or bigrams. Greedy used nine model callbacks versus
beam's 66 at the repaired cap. These count calls to the model API, not latency
or floating-point operations. Tiny brightness variants are not a real benchmark.
See [the recorded summary](example_result.json). It excludes local path details;
full state and events are produced by the runnable command.

## Execution architecture

`Step` declares a name, registered tool, dependencies, JSON arguments, maximum
attempts, and an optional guard referencing a dependency's boolean output.
Validation rejects unknown tools, missing dependencies, duplicate names, repeated
dependencies, cycles, invalid budgets and non-replay-safe tool declarations.
Arguments are deep-copied, and canonical JSON rejects nonfinite values.

The runtime hashes the complete plan, budget and registered tool versions. An
existing run database must match that fingerprint. Changing a plan or tool version
requires a new run. Tool authors must increment versions when implementations or
closed-over configuration change; Python function bodies are not introspected.
A tool's replay-safety flag is an explicit author contract, not proof of safety.

An exclusive nonblocking `flock` is held while a slice runs. A second runtime
using the same canonical database path is rejected while it is occupied. This
version targets Linux/macOS/POSIX, not Windows; a portable lock backend remains
pending. This is single-conductor orchestration, not distributed execution.

SQLite has three tables: run fingerprint and used-call count; per-step status,
attempts, result and error; and an ordered event journal. A call's budget charge
and `running` state commit before the tool is invoked. Its success/result digest
or ordinary exception commits afterwards. Completed results are loaded from the
database and passed as copied JSON to dependents.

A crash after the start commit leaves `running`; resume records recovery and
returns the step to pending. Its previous attempt and budget charge remain spent.
A stable idempotency key is derived from plan fingerprint and step name. Tools
must tolerate replay because a crash after external work but before the success
commit can repeat an effect. Exactly-once execution is not claimed. This version
accepts only replay-safe tools and has no email, payment, deployment or generic
shell action. The train tool can safely recompute from the same seed and replace
its local model file; a replay may still duplicate CPU work.

Ordinary exceptions, including invalid JSON results, retry up to the step limit.
KeyboardInterrupt and other BaseException crashes propagate and are recovered
on a later run. Retry exhaustion marks a step failed and blocks dependents.
Budget exhaustion pauses work without resetting persisted spend. A slice limit
pauses after a requested number of calls. A false guard skips its step without
spending a call; skipped results are null. A guard with a nonboolean output is
an explicit error. Completed dependencies may run while other branches fail;
there is no compensation transaction for tool side effects.

## Reproduce and inspect

Commands and environment setup are in the README. The standalone lab.py module
contains the runtime and caption-tool adapter; captioning is a pinned dependency. The example requires no model
service or network after installation. The registry exposes only four local
functions with version 1: training, evaluation, critic and final verification.
The evaluation project uses the real captioning model and its data interface;
there is no mocked benchmark in the working example.

Pause after two calls, then resume using the exact same manifest/output arguments.
`status.json` exposes run status, attempts, outputs, errors, and ordered events.
A completed run reports `completed` and five used calls. Use a new directory to
run a changed plan. State files are local trusted artifacts, not tamper-resistant
records; cached completion does not recheck files that someone modifies later.

## Tests, tradeoffs, failures and next steps

Nine runtime tests cover pause/resume and cached completion; stable retry keys;
persisted budget exhaustion; invalid plans/cycles/unsafe declarations; changed
tool versions; guarded skips; process-style crash recovery; non-JSON output and
blocked dependents; and a real train/critique/repair/resume example. Three caption
comparison tests check metric arithmetic, a hand-calculated search disagreement,
callback counts, truncation accounting and unchanged model weights.

The informal variable names and compressed statements are intentional style,
not a claim of manual-only authorship. The important rewrite is from a one-shot
experiment script to persisted tool execution, then from unconditional evaluation
to an observed-result critic and conditional repair. No fake historical rewrite
commits were created.

Limits include sequential execution, coarse retry policy, no retry backoff,
manual tool-version management, no process timeout or hard CPU/memory limit,
no untrusted-code sandbox, no artifact revalidation on cached completion, no
natural-language planner and no LLM critic. A call budget limits invocations,
not their individual runtime. SQLite result data is fully loaded in memory.
Do not register an effectful tool simply by setting replay_safe to true.

Next add typed tool result schemas and artifact revalidation, then checkpoint
caching, bounded process workers, concurrent independent graph branches, provider
adapters, adversarial planner tests and empirical evaluation of goal success.
Keep model reasoning seperate from execution authority and verify the former
against deterministic tools. Any LLM adapter must remain opt-in, with a local
or explicitly free execution path and no automatic paid calls.
