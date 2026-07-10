# Runtime Job Ledger Readback Projection

Task: 15.8 Runtime Job Ledger Readback Projection Contract.

This document defines a read-only projection over append-only runtime job
ledger snapshots for the single-user local 2T adapter runtime. It is a
control-plane readback surface only. It does not append the ledger, create
artifact directories, mutate external runtime state, start a daemon, define a
GUI, define an OS shell, build an app runtime, train, download, copy model
payloads, or generate text.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. Runtime ledgers, generated artifacts, model files,
and large adapter payloads remain external to the repository.

## Projection Inputs

`flux/runtime_job_readback.py` consumes append-only JSONL job snapshots using
the 15.1 ledger field contract. The helper may read a JSONL file, but the
projection itself trusts only the supplied snapshot rows. It does not trust
caller-provided summaries such as job counts, status counts, latest states, or
per-job history.

Each row must match the 15.1 runtime job snapshot shape:

- `schema_version: 1`;
- `record_type: runtime_job_snapshot`;
- positive `ledger_seq`;
- the required 15.1 fields including `job_id`, `created_at`, `prompt_hash`,
  `requested_domains`, `router_decision`, `adapter_ids`, `backend`,
  `base_model_id`, `base_model_path_ref`, `cache_policy`, `status`, `timings`,
  `resource_snapshot`, `artifact_paths`, and structured `error`;
- external-only `base_model_path_ref` and artifact refs using the fixed
  runtime state root and `payload_present_in_repo: false`;
- a known queue `status`: `queued`, `running`, `succeeded`, `failed`, or
  `cancelled`.

The ledger is append-only in file order. `ledger_seq` must strictly increase
across rows, and the same `job_id` must keep stable `created_at` and
`prompt_hash` values across all snapshots.

## Projection Result

The projection result has:

- `record_type`: `runtime_job_ledger_readback_projection`;
- `task_id`: `15.8 Runtime Job Ledger Readback Projection Contract`;
- `runtime_state_root`: the fixed external runtime root;
- `read_only`: `true`;
- `ledger_path_ref`: the fixed external `ledger/jobs.jsonl` reference;
- `ledger_valid`: `true` only when all rows pass the readback contract;
- `snapshot_count`: count of source snapshot rows;
- `latest_count`: count of unique `job_id` values;
- `status_counts`: aggregate status counts derived from latest snapshots only;
- `latest_jobs`: deterministic `fluxctl jobs list` input summaries sorted by
  `created_at` then `job_id`;
- `history_by_job`: complete per-job append histories sorted by `job_id`, with
  each history sorted by `ledger_seq`;
- `fluxctl_inputs.status`, `fluxctl_inputs.jobs_list`, and
  `fluxctl_inputs.jobs_show`: derived inputs for `fluxctl status`,
  `fluxctl jobs list`, and `fluxctl jobs show <job_id>`;
- `blocked_reasons`: structured blockers for malformed ledgers;
- `side_effects`: zero ledger appends, zero artifact directories, and no
  generation. This is stated as zero external state mutations for validator
  coverage.

Malformed ledgers are rejected with stable blocker codes such as
`ledger_input_contract_violation`, `ledger_snapshot_schema_violation`,
`ledger_seq_not_monotonic`, `stable_job_field_mismatch`, `unknown_status`,
`fixed_root_mismatch`, `external_ref_path_invalid`,
`external_ref_uri_mismatch`, and `non_external_payload_ref`.

## Validation Boundary

The 15.8 validator checks that:

- latest-by-`job_id` state, per-job append history, and aggregate status counts
  are derived only from JSONL snapshots;
- `fluxctl status`, `fluxctl jobs list`, and
  `fluxctl jobs show <job_id>` inputs have deterministic sort order;
- malformed ledgers are rejected for out-of-order `ledger_seq`, unstable
  `prompt_hash`, unknown status, missing required 15.1 fields, repo payload
  references, and artifact root mismatches;
- the fixed external runtime root and `ledger/jobs.jsonl` path reference are
  preserved;
- the helper does not mutate input rows or tiny runtime-server fixtures;
- runtime-server fixtures remain tiny and payload-free;
- no ledger append, artifact directory creation, external-state mutation,
  daemon, GUI, OS shell, app runtime, training, download, model payload copy,
  or generation behavior is introduced;
- the regression gate includes the 15.8 validator.
