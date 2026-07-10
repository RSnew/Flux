# Runtime Job Queue State Machine

Task: 15.3 Local Runtime Queue State Machine.

This document defines the queue state machine for runtime generation jobs in
the single-user local 2T adapter runtime. It is only a control-plane contract
and deterministic validator surface. It does not define a GUI, OS shell, daemon
supervisor, app runtime, training runner, downloader, model copier, or long
generation workflow.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. Runtime snapshots continue to be represented as
append-only job ledger rows.

## States

| State | Meaning | Terminal |
| --- | --- | --- |
| `queued` | Request accepted into the local runtime queue but not executing. | No |
| `running` | Base model and selected adapters may be active for the job. | No |
| `succeeded` | Generation completed and artifacts are referenced externally. | Yes |
| `failed` | Admission, adapter attach, backend, or generation failed. | Yes |
| `cancelled` | Local control plane cancelled the job before completion. | Yes |

Every job starts at `queued`. Terminal states have no outgoing transitions, and
self-transitions are not valid status updates.

## Allowed Transitions

| From | To | Reason |
| --- | --- | --- |
| `queued` | `running` | Worker accepted the queued local runtime job. |
| `queued` | `failed` | Job failed before execution, such as admission or fixture validation failure. |
| `queued` | `cancelled` | Job was cancelled before execution. |
| `running` | `succeeded` | Runtime generation completed and artifacts were referenced externally. |
| `running` | `failed` | Runtime generation or adapter attach failed. |
| `running` | `cancelled` | Running job was cancelled by local control plane. |

The append-only ledger records each status update as a new snapshot with the
same `job_id` and a higher `ledger_seq`; existing rows are never rewritten.

The canonical fixture is
`flux/tests/fixtures/runtime_server/job_queue_state_machine.fixture.json`.
The executable transition helper is `flux/runtime_job_state.py`.

## Validation Boundary

The 15.3 validator checks that:

- fixture states and allowed transitions match `flux/runtime_job_state.py`;
- deterministic success, failure, and cancellation paths pass;
- illegal transitions raise a hard `JobStateTransitionError`;
- terminal states cannot transition further;
- generated snapshots increase `ledger_seq` and do not mutate the source
  snapshot;
- the scope remains a single-user local runtime control plane with no GUI, OS
  shell, daemon supervisor, app runtime, training, download, or generation
  execution;
- the regression gate includes the 15.3 validator.
