# Agentic ML Lab

A durable experiment agent for model evaluation. It builds a dependency graph,
executes allowlisted tools, critiques observed results, conditionally repairs an
incomplete evaluation, and verifies the outcome. SQLite records progress so a
process restart does not discard completed steps or reset the call budget.

This first working slice is policy-driven. There is no LLM planner, natural-language
understanding, paid model call, general shell tool, network browsing or autonomous
publishing. Those capabilities are not implied by the word agentic. The aim is a
complex evaluation system built on a tested execution core rather than a pretend
chatbot wrapped around a loop. Code style is deliberately informal at the owner's
request; state transitions and failure behavior are tested.

## Run

From this standalone repository with Python 3.10+ and POSIX, install the pinned
caption-tool dependency and retain its fixture checkout:

```bash
python -m pip install "armbul-caption-search[training] @ git+https://github.com/armbul/-Image-Caption-Generator-model-.git@c75920920961c45847d0dc839ace8ed9ac5d523d"
git clone https://github.com/armbul/-Image-Caption-Generator-model-.git caption-source
git -C caption-source checkout c75920920961c45847d0dc839ace8ed9ac5d523d
export CAPTION_DATASET_MANIFEST="$PWD/caption-source/examples/rgb_dataset/manifest.json"
python -m unittest discover -p test_lab.py -v
python lab.py --manifest "$CAPTION_DATASET_MANIFEST" --output artifacts/agent-run --slice-calls 2
python lab.py --manifest "$CAPTION_DATASET_MANIFEST" --output artifacts/agent-run
```

The first command slice pauses after training and the deliberately short decode.
The second resumes, critiques truncation, repairs the evaluation, and finalizes.
Repeating the second command returns stored completion without new tool calls.
`run.sqlite`, `run.sqlite.lock`, `model.npz` and `status.json` live under the output
directory and are ignored by Git. No body/camera records are used by this project.

Read [the system walkthrough](SYSTEM_EXPLAINED.md), [roadmap](ROADMAP.md), and
[development log](DEVELOPMENT_LOG.md). Code and authored synthetic examples use
the included MIT license.

Read the [tool contracts and checkpoint receipts guide](TOOL_CONTRACTS.md).
Evaluator and critic outputs now have exact schemas and cross-field checks, so a
JSON-shaped but internally inconsistent result cannot silently drive repair.
Read [tool capability manifests](CAPABILITIES.md) for the deny-before-call policy,
durable fingerprint behaviour and security limits.
Read [timeout-bounded workers](BOUNDED_WORKERS.md) for child-process execution,
budget and retry behaviour, tests and the remaining isolation limits.
Workers now also use declared run directories and bounded JSON result payloads.
Timed workers can additionally apply a positive per-file write ceiling. The limit,
tests, working example and remaining filesystem risks are in the same guide.

See [reading worker results before joining](BOUNDED_WORKERS.md) for the latest behaviour and reproduction steps.

See [bound worker file descriptors](BOUNDED_WORKERS.md) for the behaviour and reproduction steps.

See [validate deadlines before launching workers](BOUNDED_WORKERS.md) for reproduction steps.

See [cap worker virtual address space](BOUNDED_WORKERS.md) for reproduction steps.

See [apply a memory ceiling to the caption workflow](BOUNDED_WORKERS.md) for reproduction steps.

See [keep inherited worker ceilings intact](BOUNDED_WORKERS.md) for reproduction steps.

See [return canonical json from timed workers](BOUNDED_WORKERS.md) for reproduction steps.

See [record effective worker limits in success receipts](BOUNDED_WORKERS.md) for reproduction steps.

See [record applied limits on worker exceptions](BOUNDED_WORKERS.md) for reproduction steps.

See [record configured deadlines on worker timeouts](BOUNDED_WORKERS.md) for reproduction steps.

See [distinguish worker timeout phases](BOUNDED_WORKERS.md) for reproduction steps.

See [preserve worker limits when exit times out](BOUNDED_WORKERS.md) for reproduction steps.

See [identify timed-out attempts in retry events](BOUNDED_WORKERS.md) for reproduction steps.

See [record remaining budget after worker timeouts](BOUNDED_WORKERS.md) for reproduction steps.

See [expose persisted budget in run summaries](BOUNDED_WORKERS.md) for reproduction steps.

See [configure the workflow call budget](BOUNDED_WORKERS.md) for reproduction steps.

