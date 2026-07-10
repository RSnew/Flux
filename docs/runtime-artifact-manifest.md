# Runtime Artifact Manifest

Task: 15.14 Runtime Artifact Manifest Contract.

This document defines a no-side-effect artifact manifest contract, not an artifact writer, for the
single-user local 2T adapter runtime. It validates metadata for external
artifact refs produced by a future local runner and normalized by the 15.13
invocation result capture. It is artifact metadata validation, not an artifact
writer, backend runner, ledger appender, daemon, GUI, OS shell, or app runtime.
It does not invoke a backend, append the ledger, create artifact files, create
artifact directories, mutate the external runtime root, train, download, copy
model payloads, or perform generation.

The runtime state root remains fixed:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to code, docs, a tiny JSON
fixture, and validators. Runtime ledgers, generated artifacts, model weights,
large adapter payloads, raw prompt text, generated response text, and copied
external runtime state remain outside the repository.

## Manifest Inputs

`flux/runtime_artifact_manifest.py` consumes:

- one successful 15.13 invocation result capture with `would_capture: true`;
- one caller-provided artifact manifest metadata object for the same `job_id`,
  `result_capture_hash`, `invocation_plan_hash`, `backend`, terminal `status`,
  fixed runtime state root, and exact `artifact_paths`.

The 15.13 capture must be marker-valid, read-only, dry-run only, fixed-root,
unblocked, and hash-bound: `result_capture_hash` must match the embedded
`completion_input_metadata`. The manifest cannot repair or reinterpret a
failed capture.

The artifact manifest metadata must match this exact field set:

- `job_id`;
- `result_capture_hash`;
- `invocation_plan_hash`;
- `backend`;
- terminal `status`;
- `runtime_state_root`;
- exact `artifact_paths` accepted by 15.13;
- `items`.

`items` contains one entry for each non-null artifact path accepted by 15.13.
Null artifact paths do not get manifest entries. Missing or extra manifest
entries are rejected.

## Manifest Items

Each manifest item must contain:

- external-only `path_ref` under `artifacts/<job_id>/`;
- `artifact_kind`;
- `content_type`;
- bounded `byte_count`;
- `sha256`;
- `created_at`.

`artifact_kind` must match one 15.1 artifact path field:
`generated_text`, `log`, or `metrics`. The item `path_ref` must exactly match
the corresponding non-null 15.13 artifact path. It must use
`external_runtime_state_ref`, the fixed runtime root, canonical
`runtime-state://<relative_path>` URI form, and `payload_present_in_repo:
false`.

The manifest bounds artifact count to the 15.1 artifact field count, bounds
each `byte_count`, and bounds total manifest bytes. It rejects repo-local model
or adapter payload refs, model-weight and adapter-payload suffixes such as
`.gguf`, `.safetensors`, `.ckpt`, `.pt`, `.pth`, `.bin`, `.mlx`, and `.adpt`,
and path refs outside `artifacts/<job_id>/`.

The manifest must not inline raw prompt text, generated response text, model
weights, adapter payloads, payload bytes, or copied external runtime state.
Unexpected inline fields such as `prompt_text`, `generated_response_text`,
`output_text`, `response_text`, `text`, `content`, `body`, `payload`, or
`bytes` are rejected.

## Manifest Result

The output record type is `runtime_artifact_manifest`.

Accepted manifests report:

- `would_accept_manifest`;
- deterministic `artifact_manifest_hash`;
- `artifact_manifest_metadata` containing the capture binding, exact
  `artifact_paths`, sorted item metadata, `artifact_count`, and
  `total_byte_count`.

Rejected manifests report `would_accept_manifest: false` with structured
`blocked_reasons`. Common rejection codes include:

- `result_capture_contract_violation`;
- `result_capture_hash_invalid`;
- `result_capture_hash_mismatch`;
- `manifest_invalid`;
- `manifest_binding_mismatch`;
- `terminal_status_invalid`;
- `artifact_paths_mismatch`;
- `manifest_items_invalid`;
- `artifact_count_out_of_bounds`;
- `artifact_item_invalid`;
- `artifact_kind_invalid`;
- `artifact_content_type_invalid`;
- `artifact_byte_count_out_of_bounds`;
- `artifact_total_bytes_out_of_bounds`;
- `artifact_sha256_invalid`;
- `artifact_created_at_invalid`;
- `artifact_path_ref_invalid`;
- `fixed_root_mismatch`;
- `non_external_payload_ref`;
- `model_or_adapter_payload_ref`;
- `manifest_path_mismatch`;
- `manifest_entries_mismatch`;
- `raw_text_forbidden`.

Side effects are always zero: zero backend invocations, zero generation, zero
ledger appends, zero artifact files, zero artifact directories, zero external state mutations,
zero model file copies, and zero downloads.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_artifact_manifest.fixture.json`.

## Validation Boundary

`flux/tests/validate_runtime_artifact_manifest.py` confirms:

- accepted manifests for `succeeded`, `failed`, and `cancelled` terminal
  captures;
- exact binding to 15.13 `result_capture_hash`;
- exact binding to 15.13 `invocation_plan_hash`, backend, terminal status,
  fixed runtime root, and `artifact_paths`;
- exact item coverage for non-null artifact refs;
- bounded artifact count and total bytes;
- bounded item `byte_count`, valid `sha256`, `created_at`, `artifact_kind`,
  and `content_type`;
- rejection of repo-local model payload and adapter payload refs;
- rejection of raw prompt text, generated response text, model weights,
  adapter payloads, payload bytes, and copied external runtime state;
- deterministic `artifact_manifest_hash`;
- input and tiny fixture immutability;
- zero side effects;
- regression-gate registration.
