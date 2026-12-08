# Tool output contracts and checkpoint receipts

A syntactically valid JSON value can still have the wrong type. Register
`Tool(call, validate=validator)` and have the validator raise `ValueError`
on invalid data. It receives the JSON-decoded representation. For example,
require `type(value.get("count")) is int` when a Boolean should be rejected.
Invalid fresh outputs consume an attempt under the existing retry policy.

Before resume does any work, the runtime calls available validators on
stored successful results. The training tool requires a receipt containing
only `checkpoint_sha256`, validates its format and hashes the current
`model.npz`. A missing or modified file causes a clear error, even for a
completed run. Restore the exact checkpoint or choose a new output
directory. The prior status file remains a snapshot of the last successful
invocation. Validation itself does not consume tool calls.

Follow the README setup and run the two example invocations. The bundled
synthetic workflow completed in five tool calls. All 11 tests passed locally,
including a Boolean rejected by an integer contract, recovery on retry,
and rejection of both modified and missing checkpoints on resume.

Validators are opt-in and should be read-only. The tool version remains the
author-controlled marker for incompatible changes. The training receipt
validation works with existing valid receipts. Other demo tools still use
their original validation, and file checks do not lock out external writers.
Next define evaluation and critic schemas with cross-field checks.
