# Runtime Job Claim Plan

Task: 15.9 Runtime Job Claim Plan Contract.

This document defines a no-side-effect claim/start plan for one queued job in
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

## Claim Plan Inputs

`flux/runtime_job_claim_plan.py` consumes two caller-provided objects plus an
optional explicit `job_id`:

- a valid 15.8 readback projection over append-only runtime job snapshots;
- ledger metadata describing the fixed external `ledger/jobs.jsonl` path and
  current append-only sequence state;
- optional explicit `job_id` selection. When omitted, the planner uses
  deterministic oldest queued selection from the 15.8 `latest_jobs` order.

The 15.8 readback projection must be marker-valid, read-only, fixed-root,
`ledger_valid: true`, and unblocked. The planner uses the projection's full
per-job history to find the latest snapshot for each job. It does not read,
repair, or summarize external state itself.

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

The planner requires the selected latest job state to be `queued`, enforces the
known `queued` -> `running` transition from the 15.3 state machine, computes
`next_ledger_seq` as `current_max_ledger_seq + 1`, and requires the caller's
`current_max_ledger_seq` to exactly match the maximum `ledger_seq` visible in
the 15.8 projection before claim planning. If metadata is behind the
projection, the planner reports `ledger_metadata_stale`; if metadata is newer
than the projection, the planner reports `readback_projection_stale`. It
deep-copies the selected queued snapshot, changes only `ledger_seq` and
`status`, and hashes the exact `running` snapshot that a future local runner
invocation would append.

## Claim Plan Result

The result has:

- `record_type`: `runtime_job_claim_plan`;
- `task_id`: `15.9 Runtime Job Claim Plan Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `dry_run_only`: `true`;
- `selection_mode`: `oldest_queued` or `explicit_job_id`;
- `ledger_path_ref`: the fixed external `ledger/jobs.jsonl` reference;
- `next_ledger_seq`: the computed append-only sequence for accepted plans;
- `status_transition`: `queued` -> `running`;
- `claim_token`: a deterministic canonical SHA-256 token bound to the selected
  job, source sequence, next sequence, transition, and planned snapshot hash;
- `snapshot_hash`: the deterministic hash of `snapshot_to_append`;
- `snapshot_to_append`: the exact `running` snapshot copy that would be
  appended, present only for accepted plans;
- `would_claim`: `true` only when selection, transition, projection, and ledger
  metadata are all valid;
- `blocked_reasons`: stable structured objects with `code`, `stage`, `field`,
  `message`, and optional `details`;
- `side_effects`: zero ledger appends, zero artifact directories, zero external
  state mutations, and no generation. The same contract is stated explicitly as
  zero external state mutations for validator coverage.

Blocked reason codes are control-plane level:
`readback_projection_contract_violation`, `selection_contract_violation`,
`job_not_found`, `job_not_queued`, `no_queued_jobs`, `transition_not_allowed`,
`ledger_metadata_stale`, `readback_projection_stale`,
`ledger_metadata_contract_violation`, `ledger_path_ref_invalid`,
`fixed_root_mismatch`, and
`non_external_payload_ref`.

## Validation Boundary

The 15.9 validator checks that:

- oldest queued selection is deterministic and follows the 15.8 latest-job
  ordering;
- explicit `job_id` selection can claim a queued job and rejects missing or
  non-queued jobs;
- accepted plans enforce `queued` -> `running`, compute `next_ledger_seq` only
  from caller-provided ledger metadata, and emit deterministic `claim_token`,
  `snapshot_hash`, and `snapshot_to_append`;
- stale ledger metadata, stale readback projections with newer ledger metadata,
  fixed-root mismatches, invalid 15.8 projections, and no-queued-job cases
  return structured blocked reasons;
- inputs and tiny runtime-server fixtures are not mutated;
- runtime-server fixtures remain tiny and payload-free;
- no ledger append, artifact directory creation, external-state mutation,
  daemon, GUI, OS shell, app runtime, training, download, model payload copy, or
  generation behavior is introduced;
- the regression gate includes the 15.9 validator.
