# Runtime Invocation Result Capture

Task: 15.13 Runtime Invocation Result Capture Contract.

This document defines a no-side-effect capture contract for caller-provided
backend result metadata in the single-user local 2T adapter runtime. It is
result normalization for a later 15.10 completion plan, not a backend runner.
It does not invoke a backend, append the ledger, create artifact directories,
mutate external runtime state, start a daemon, define a GUI, define an OS
shell, build an app runtime, train, download, copy model payloads, or generate
text.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, tiny JSON
fixtures, and validators. Runtime ledgers, generated artifacts, model files,
large adapter payloads, raw prompts, and generated response text remain
outside the repository.

## Capture Inputs

`flux/runtime_invocation_result_capture.py` consumes:

- one successful 15.12 backend invocation plan with `would_invoke: true`;
- one caller-provided backend result metadata object for the same
  `job_id`, `invocation_token`, `invocation_plan_hash`, `backend`, and fixed
  runtime root.

The 15.12 plan must be marker-valid, read-only, dry-run only, fixed-root,
unblocked, and hash-bound: `invocation_plan_hash` must match the embedded
`invocation_plan`, and `invocation_token` must match the canonical token for
that plan.

The backend result metadata must match this exact field set:

- `job_id`;
- `invocation_token`;
- `invocation_plan_hash`;
- `backend`;
- terminal `status`;
- bounded `timings`;
- bounded `resource_snapshot`;
- external-only `artifact_paths`;
- structured `error` or `null`.

The capture contract rejects top-level raw prompt or response fields such as
`prompt_text`, `raw_prompt`, `generated_text`, `output_text`, `response_text`,
or `text`. The ledger-facing metadata stores only hashes and external artifact
refs.

## Terminal Metadata

Terminal statuses are limited to the 15.3 and 15.10 terminal set:
`succeeded`, `failed`, and `cancelled`.

`timings` must exactly match the 15.1 timing field set, with values either
`null` or bounded non-negative numbers. `resource_snapshot` must exactly match
the 15.1 resource field set, with bounded non-negative integers.

`artifact_paths` must exactly match the 15.1 artifact field set. Every non-null
artifact ref must be an `external_runtime_state_ref` under:

`artifacts/<job_id>/`

Every artifact ref must use the fixed runtime root, canonical
`runtime-state://<relative_path>` URI form, and `payload_present_in_repo:
false`. Non-null artifact refs must match the 15.12 invocation plan so a future
runner cannot redirect output after planning. `succeeded` captures require all
artifact refs to be non-null; `failed` and `cancelled` captures may leave
`generated_text` null while preserving log and metrics refs.

`failed` captures require structured `error`. `succeeded` captures require
`error: null`. `cancelled` captures may include a structured cancellation error
or `null`.

The result must not carry repo-local model or adapter payload references.
Unexpected payload fields are rejected with `backend_result_invalid`, and
artifact payloads marked present in the repository are rejected with
`non_external_payload_ref`.

## Capture Result

The output record type is `runtime_invocation_result_capture`.

Accepted captures report:

- `would_capture`;
- deterministic `result_capture_hash`;
- deterministic `result_capture_token`;
- `completion_input_metadata` for the later 15.10 completion plan, containing
  `job_id`, terminal status, backend, invocation binding fields, bounded
  timings, bounded resource snapshot, external artifact refs, and structured
  error metadata.

Rejected captures report `would_capture: false` with structured
`blocked_reasons`. Common rejection codes include:

- `invocation_plan_contract_violation`;
- `invocation_plan_hash_mismatch`;
- `invocation_token_mismatch`;
- `result_invocation_mismatch`;
- `backend_result_invalid`;
- `terminal_status_invalid`;
- `result_timings_invalid`;
- `result_timing_out_of_bounds`;
- `resource_snapshot_invalid`;
- `resource_snapshot_out_of_bounds`;
- `artifact_paths_invalid`;
- `artifact_path_required`;
- `artifact_path_ref_invalid`;
- `artifact_path_mismatch`;
- `fixed_root_mismatch`;
- `non_external_payload_ref`;
- `terminal_error_required`;
- `terminal_error_forbidden`;
- `terminal_error_invalid`;
- `raw_text_forbidden`.

Side effects are always zero: zero backend invocations, zero ledger appends,
zero artifact directories, zero external state mutations, zero model file
copies, zero downloads, and no generation.

This excludes daemon, GUI, OS shell, and app runtime behavior from the capture
surface.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_invocation_result_capture.fixture.json`.

## Validation Boundary

`flux/tests/validate_runtime_invocation_result_capture.py` confirms:

- accepted captures for `succeeded`, `failed`, and `cancelled` terminal
  statuses;
- exact binding to 15.12 `invocation_token` and `invocation_plan_hash`;
- terminal status compatibility with 15.3 and 15.10;
- bounded timing and resource metadata;
- fixed-root external artifact refs under `artifacts/<job_id>/`;
- artifact refs matching the 15.12 invocation plan;
- structured error requirements;
- rejection of raw prompt/generated text fields and repo-local payload refs;
- deterministic `result_capture_hash` and `result_capture_token`;
- input and tiny fixture immutability;
- zero side effects;
- regression-gate registration.
