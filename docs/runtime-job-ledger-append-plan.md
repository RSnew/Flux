# Runtime Job Ledger Append Plan

Task: 15.7 Runtime Job Ledger Append Plan Contract.

This document defines a no-side-effect append plan for a queued job in the
single-user local 2T adapter runtime after it has already passed the 15.6
admission dry-run. It is a control-plane planning surface only. It does not
append the ledger, create artifact directories, mutate external runtime state,
start a daemon, define a GUI, define an OS shell, build an app runtime, train,
download, copy model payloads, or generate text.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. Model files, generated artifacts, and large adapter
payloads remain external to the repository.

## Append Plan Inputs

`flux/runtime_job_ledger_append_plan.py` accepts four caller-provided objects:

- a queued runtime job snapshot using the 15.1 ledger fields;
- the 15.6 admission dry-run decision for that same `job_id`;
- ledger metadata that describes the fixed external ledger path and the current
  append-only sequence state;
- an admission recheck context containing the 15.6 resource budget, already
  loaded runtime-state documents, and the checked state-root path.

The 15.6 admission decision must include the dry-run contract markers
`schema_version: 1`, `record_type: runtime_job_admission_dry_run`, and
`task_id: 15.6 Runtime Job Admission Dry-Run Contract`. A passing decision must
also report `status_on_admit: queued`, an empty `blocked_reasons` list, zero
side effects, a passing embedded 15.5 preflight result, a passing embedded 15.4
resource guardrail result, and `job_snapshot_hash`, the canonical SHA-256 of the
exact job snapshot that passed admission. The append planner recomputes that
hash from the caller-provided snapshot and rejects any mismatch before it can
return `would_append: true`.

Shape and hash checks are not sufficient by themselves. Before any append plan
can return `would_append: true`, the helper recomputes the 15.6 dry-run from
the append snapshot, the recheck budget, and the runtime-state documents. The
caller-provided admission decision must match that local recomputed 15.6
decision. This prevents accepting a forged minimal admission object, a full
forged admission object with complete markers and a correct hash, or reusing a
passing admission decision with modified `adapter_ids`, `backend`,
`cache_policy`, or `base_model_path_ref` fields.

The ledger metadata must declare `append_only: true`, the fixed
`runtime_state_root`, `current_max_ledger_seq`, `known_job_ids`, and this
external ledger path reference:

```json
{
  "kind": "external_runtime_state_ref",
  "root": "/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server",
  "relative_path": "ledger/jobs.jsonl",
  "uri": "runtime-state://ledger/jobs.jsonl",
  "payload_present_in_repo": false
}
```

The helper computes `next_ledger_seq` as `current_max_ledger_seq + 1`, deep
copies the queued job snapshot, sets the copy's `ledger_seq` to that next
sequence number, and hashes the exact canonical JSON snapshot that would be
appended. The hash uses sorted JSON keys, compact separators, UTF-8 bytes, and
a `sha256:` prefix.

## Append Plan Result

The result has:

- `record_type`: `runtime_job_ledger_append_plan`;
- `task_id`: `15.7 Runtime Job Ledger Append Plan Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `dry_run_only`: `true`;
- `ledger_path_ref`: the fixed external `ledger/jobs.jsonl` reference;
- `next_ledger_seq`: the computed append-only sequence for accepted plans;
- `snapshot_hash`: the deterministic hash of `snapshot_to_append`;
- `snapshot_to_append`: the exact queued snapshot copy that would be appended,
  present only for accepted plans;
- `would_append`: `true` only when the admission decision, local admission
  recheck, job snapshot, and ledger metadata are all valid;
- `blocked_reasons`: stable structured objects with `code`, `stage`, `field`,
  `message`, and optional `details`;
- `side_effects`: zero ledger appends, zero artifact directories, zero external
  state mutations, and no generation. The same contract is stated explicitly as
  zero external state mutations for validator coverage.

Blocked reason codes are control-plane level: `admission_contract_violation`,
`admission_not_passed`, `admission_job_mismatch`,
`admission_snapshot_hash_mismatch`, `job_snapshot_contract_violation`,
`admission_recheck_missing`, `admission_recheck_contract_violation`,
`admission_recheck_failed`, `admission_recheck_mismatch`,
`artifact_path_not_empty`,
`ledger_metadata_contract_violation`, `ledger_path_ref_invalid`,
`fixed_root_mismatch`, `non_external_payload_ref`, and `duplicate_job_id`.

## Validation Boundary

The 15.7 validator checks that:

- accepted plans require a marker-valid passing 15.6 admission decision for the
  same `job_id` and exact `job_snapshot_hash`;
- forged minimal admission decisions without the 15.6 schema/task/record
  markers, `status_on_admit`, empty blockers, and passing embedded
  preflight/guardrail shapes are rejected;
- a full forged admission decision with valid 15.6 markers, passing embedded
  shapes, empty blockers, and a correct hash is rejected when recomputing the
  15.6 dry-run finds an unindexed adapter;
- same-`job_id` tampering of `adapter_ids`, `backend`, `cache_policy`, and
  `base_model_path_ref` is rejected before append planning succeeds;
- the fixed external runtime root and `ledger/jobs.jsonl` path reference are
  preserved;
- `next_ledger_seq` is derived only from caller-provided ledger metadata;
- the planned snapshot hash matches an independent canonical SHA-256
  calculation;
- duplicate job ids, failed admission decisions, root mismatches, and
  non-append-only metadata return structured blocked reasons;
- inputs and tiny runtime-server fixtures are not mutated;
- runtime-server fixtures remain tiny and payload-free;
- no ledger append, artifact directory creation, external-state mutation,
  daemon, GUI, OS shell, app runtime, training, download, model payload copy, or
  generation behavior is introduced;
- the regression gate includes the 15.7 validator.
