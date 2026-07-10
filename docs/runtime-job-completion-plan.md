# Runtime Job Completion Plan

Task: 15.10 Runtime Job Completion Plan Contract.

This document defines a no-side-effect completion plan for one running job in
the single-user local 2T adapter runtime. It is a control-plane planning
surface only. It does not append the ledger, create artifact directories,
mutate external runtime state, start a daemon, define a GUI, define an OS
shell, build an app runtime, train, download, copy model payloads, or generate
text.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. Runtime ledgers, generated artifacts, model files,
and large adapter payloads remain external to the repository.

## Completion Plan Inputs

`flux/runtime_job_completion_plan.py` consumes caller-provided control-plane
objects:

- a valid 15.8 readback projection over append-only runtime job snapshots;
- ledger metadata describing the fixed external `ledger/jobs.jsonl` path and
  current append-only sequence state;
- an explicit `job_id`;
- a requested terminal status: `succeeded`, `failed`, or `cancelled`;
- complete replacement `timings`, `resource_snapshot`, `artifact_paths`, and
  `error` values for the planned terminal snapshot.

The 15.8 readback projection must be marker-valid, read-only, fixed-root,
`ledger_valid: true`, and unblocked. The planner uses the projection's full
per-job history to find the latest snapshot for the requested `job_id`. It does
not read, repair, or summarize external state itself.

The ledger metadata must declare `append_only: true`, the fixed
`runtime_state_root`, `current_max_ledger_seq`, optional string `known_job_ids`,
and this external ledger path reference:

```json
{
  "kind": "external_runtime_state_ref",
  "root": "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server",
  "relative_path": "ledger/jobs.jsonl",
  "uri": "runtime-state://ledger/jobs.jsonl",
  "payload_present_in_repo": false
}
```

The planner requires the selected latest job state to be `running`, then
enforces one of the known 15.3 state transitions: `running` -> `succeeded`,
`running` -> `failed`, or `running` -> `cancelled`. It computes
`next_ledger_seq` as `current_max_ledger_seq + 1`, and requires the caller's
`current_max_ledger_seq` to exactly match the maximum `ledger_seq` visible in
the 15.8 projection before completion planning. If metadata is behind the
projection, the planner reports `ledger_metadata_stale`; if metadata is newer
than the projection, the planner reports `readback_projection_stale`.

The terminal update fields are bounded and external-only:

- `timings` must exactly match the 15.1 timing field set, with values either
  null or bounded non-negative numbers;
- `resource_snapshot` must exactly match the 15.1 resource field set, with
  bounded non-negative integers;
- `artifact_paths` must exactly match the 15.1 artifact field set, and every
  non-null artifact path must be an external runtime-state reference under the
  fixed root with `payload_present_in_repo: false`;
- `succeeded` snapshots require non-null external artifact references and
  `error: null`;
- `failed` snapshots require structured `error`;
- `cancelled` snapshots may carry a structured cancellation error or null.

The planner deep-copies the selected running snapshot, changes `ledger_seq`,
`status`, `timings`, `resource_snapshot`, `artifact_paths`, and `error`, then
hashes the exact terminal snapshot that a future local runner invocation would
append.

## Completion Plan Result

The result has:

- `record_type`: `runtime_job_completion_plan`;
- `task_id`: `15.10 Runtime Job Completion Plan Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `dry_run_only`: `true`;
- `requested_job_id` and resolved `job_id`;
- `requested_terminal_status`;
- `ledger_path_ref`: the fixed external `ledger/jobs.jsonl` reference;
- `next_ledger_seq`: the computed append-only sequence for accepted plans;
- `status_transition`: `running` -> `succeeded`, `running` -> `failed`, or
  `running` -> `cancelled`;
- `completion_token`: a deterministic canonical SHA-256 token bound to the
  selected job, source sequence, next sequence, transition, and planned
  snapshot hash;
- `snapshot_hash`: the deterministic hash of `snapshot_to_append`;
- `snapshot_to_append`: the exact terminal snapshot copy that would be
  appended, present only for accepted plans;
- `would_complete`: `true` only when selection, transition, projection, ledger
  metadata, terminal fields, and external artifact refs are all valid;
- `blocked_reasons`: stable structured objects with `code`, `stage`, `field`,
  `message`, and optional `details`;
- `side_effects`: zero ledger appends, zero artifact directories, zero
  external state mutations, and no generation.

The same no-side-effect contract is stated explicitly as zero external state mutations for validator coverage.

Blocked reason codes are control-plane level:
`readback_projection_contract_violation`, `selection_contract_violation`,
`job_not_found`, `job_not_running`, `terminal_status_invalid`,
`transition_not_allowed`, `ledger_metadata_stale`,
`readback_projection_stale`, `completion_timings_invalid`,
`completion_timing_out_of_bounds`, `resource_snapshot_invalid`,
`resource_snapshot_out_of_bounds`, `artifact_paths_invalid`,
`artifact_path_required`, `artifact_path_ref_invalid`,
`terminal_error_required`, `terminal_error_forbidden`,
`terminal_error_invalid`, `ledger_metadata_contract_violation`,
`ledger_path_ref_invalid`, `fixed_root_mismatch`, and
`non_external_payload_ref`.

## Validation Boundary

The 15.10 validator checks that:

- accepted plans produce deterministic terminal snapshots for `running` ->
  `succeeded`, `running` -> `failed`, and `running` -> `cancelled`;
- accepted plans compute `next_ledger_seq` only from caller-provided ledger
  metadata after it exactly matches the 15.8 projection max `ledger_seq`;
- accepted plans emit deterministic `completion_token`, `snapshot_hash`, and
  `snapshot_to_append`;
- non-running jobs, missing failed-job errors, succeeded jobs with errors,
  invalid terminal statuses, stale ledger metadata, stale readback projections,
  invalid 15.8 projections, artifact fixed-root mismatches, repo payload refs,
  unbounded timings, and out-of-bounds resources return structured blocked
  reasons;
- inputs and tiny runtime-server fixtures are not mutated;
- runtime-server fixtures remain tiny and payload-free;
- no ledger append, artifact directory creation, external-state mutation,
  daemon, GUI, OS shell, app runtime, training, download, model payload copy, or
  generation behavior is introduced;
- the regression gate includes the 15.10 validator.
