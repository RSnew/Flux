# Runtime Job Audit Snapshot

Task: 15.15 Runtime Job Audit Snapshot Contract.

This document defines a no-side-effect audit-snapshot contract for one terminal
job in the single-user local 2T adapter runtime. It is a deterministic
read-only metadata projection across the 15.1 append-only ledger contract, the
15.8 readback projection, the 15.10 completion plan, the 15.11 prompt
envelope, the 15.12 backend invocation plan, the 15.13 invocation result
capture, and the 15.14 artifact manifest. It is not a backend runner,
artifact reader, ledger appender, daemon, GUI, OS shell, app runtime, or
supervisor.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, a tiny JSON
fixture, and validators. Runtime ledgers, generated artifacts, model weights,
large adapter payloads, raw prompt text, generated response text, private
prompt bodies, and copied external runtime state remain outside the repository.

## Audit Inputs

`flux/runtime_job_audit_snapshot.py` consumes caller-provided metadata records
only:

- one terminal 15.1 job ledger snapshot;
- one successful 15.8 readback projection whose latest history contains that
  exact terminal snapshot;
- one successful 15.10 completion plan whose `snapshot_to_append` is that exact
  terminal snapshot;
- one successful 15.11 prompt envelope plan for the same `job_id` and
  `prompt_hash`;
- one successful 15.12 backend invocation plan for the same job, backend,
  base model, adapter ids, cache policy, prompt envelope hash, and
  `claim_token`;
- one successful 15.13 invocation result capture for the same
  `invocation_plan_hash`, terminal status, timings, resource snapshot, artifact
  paths, and structured error;
- one successful 15.14 artifact manifest plan for the same
  `result_capture_hash`, `artifact_manifest_hash`, backend, terminal status,
  and exact `artifact_paths`;
- one compact caller-provided audit snapshot metadata object.

The helper does not open artifact files, read generated response text, read raw
prompt text, mmap/load model weights, mmap/load adapter payloads, inspect
private prompt bodies, or copy external runtime state into the repository.

## Snapshot Binding

The audit snapshot metadata must bind:

- `job_id`;
- `ledger_seq`;
- `prompt_hash`;
- `requested_domains`;
- `router_decision`;
- `adapter_ids`;
- `backend`;
- `base_model_id`;
- `base_model_path_ref`;
- `cache_policy`;
- terminal `status`;
- fixed `runtime_state_root`;
- bounded `timings`;
- bounded `resource_snapshot`;
- exact `artifact_paths`;
- `claim_token`;
- `completion_plan_hash`;
- `prompt_envelope_hash`;
- `invocation_plan_hash`;
- `result_capture_hash`;
- `artifact_manifest_hash`;
- `artifact_manifest_metadata` already accepted by 15.14.

`completion_plan_hash` is the deterministic hash of the accepted 15.10
completion-plan metadata: job id, source ledger sequence, next ledger sequence,
status transition, `completion_token`, `snapshot_hash`, terminal
`snapshot_to_append`, task id, record type, and fixed runtime state root. The
audit snapshot cannot invent this hash or substitute a different terminal
snapshot.

All external references must use `external_runtime_state_ref`, the fixed root,
canonical `runtime-state://<relative_path>` URI form, and
`payload_present_in_repo: false`. Artifact refs must stay under
`artifacts/<job_id>/`; repo-local model or adapter payload refs and artifact
refs ending in model or adapter payload suffixes such as `.gguf`,
`.safetensors`, `.ckpt`, `.pt`, `.pth`, `.bin`, `.mlx`, or `.adpt` are
rejected.

## Rejections

The audit contract rejects:

- mismatched `job_id`;
- mismatched `ledger_seq`;
- mismatched `prompt_hash`;
- mismatched requested domains or router decision;
- mismatched adapter ids;
- mismatched `backend`;
- mismatched base model refs;
- mismatched cache policy;
- mismatched terminal `status`;
- mismatched timings or resource summaries;
- mismatched `claim_token`;
- mismatched `completion_plan_hash`;
- mismatched `prompt_envelope_hash`;
- mismatched `invocation_plan_hash`;
- mismatched `result_capture_hash`;
- mismatched `artifact_manifest_hash`;
- mismatched or non-external `artifact_paths`;
- fixed-root refs that point outside
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`;
- missing or extra chain records;
- repo-local model or adapter payload refs;
- non-external artifact refs;
- raw prompt text, generated response text, model weights, adapter payloads,
  payload bytes, or copied external runtime state in audit metadata.

Common rejection codes include `ledger_snapshot_contract_violation`,
`readback_projection_contract_violation`, `readback_terminal_snapshot_mismatch`,
`completion_plan_contract_violation`, `completion_snapshot_mismatch`,
`completion_plan_hash_mismatch`, `prompt_envelope_hash_mismatch`,
`invocation_plan_hash_mismatch`, `result_capture_hash_mismatch`,
`artifact_manifest_hash_mismatch`, `claim_token_mismatch`, `job_id_mismatch`,
`prompt_hash_mismatch`, `adapter_ids_mismatch`, `backend_mismatch`,
`base_model_ref_mismatch`, `fixed_root_mismatch`, `non_external_payload_ref`,
`non_external_artifact_ref`, `model_or_adapter_payload_ref`, and
`raw_text_forbidden`.

## Audit Result

The output record type is `runtime_job_audit_snapshot`.

Accepted snapshots report:

- deterministic `would_accept_snapshot`;
- deterministic `audit_snapshot_hash`;
- compact `snapshot_metadata`;
- structured `blocked_reasons`.

The accepted `snapshot_metadata` contains only ids, hashes, bounded timings,
bounded resource summaries, external path refs, cache policy, router metadata,
and artifact metadata already accepted by 15.14. It does not inline raw prompt
text, generated response text, model weights, adapter payloads, payload bytes,
or copied external runtime state.

Side effects are always zero: zero backend invocations, zero generation, zero
ledger appends, zero artifact files opened, zero artifact files read, zero
artifact files created, zero artifact directories, zero external state
mutations, zero prompt bodies read, zero model weights loaded, zero adapter payloads loaded,
zero model file copies, zero downloads, and zero training runs.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_audit_snapshot.fixture.json`.

## Validation Boundary

`flux/tests/validate_runtime_job_audit_snapshot.py` confirms:

- accepted audit snapshots for `succeeded`, `failed`, and `cancelled` terminal
  jobs;
- complete chain binding from 15.1 through 15.14;
- final 15.8 readback projection contains the exact terminal snapshot;
- exact 15.10 completion-plan snapshot and deterministic
  `completion_plan_hash`;
- exact 15.11 `prompt_envelope_hash`;
- exact 15.12 `claim_token` and `invocation_plan_hash`;
- exact 15.13 `result_capture_hash`;
- exact 15.14 `artifact_manifest_hash` and artifact metadata;
- fixed external runtime root and external-only path refs;
- deterministic `audit_snapshot_hash`;
- bounded metadata with no raw prompt text, generated response text, model
  weights, adapter payloads, payload bytes, or copied external runtime state;
- input and tiny fixture immutability;
- zero side effects;
- regression-gate registration.
