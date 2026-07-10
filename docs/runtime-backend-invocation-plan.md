# 15.12 Runtime Backend Invocation Plan Contract

This contract defines the no-side-effect backend invocation plan for the
single-user local 2T adapter runtime. It is a planning contract only. It does
not invoke a backend, append the ledger, create artifact directories, mutate
the external runtime state root, start a daemon, build a GUI, build an OS shell,
build an app runtime, run training, download data or models, copy model
payloads, or generate text.

The fixed runtime state root is:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/runtime-server`

Repository artifacts for this task are limited to docs, a small helper, tiny
fixtures, and validators. Model files, large adapters, generated artifacts, and
private prompts remain outside the repository.

## Inputs

`flux/runtime_backend_invocation_plan.py` consumes:

- one 15.1 runtime job snapshot whose latest `status` is `running`;
- the successful 15.9 claim plan that produced exactly that running snapshot;
- one successful 15.11 prompt envelope plan for the same `job_id`,
  `prompt_hash`, requested domains, and router decision;
- bounded generation settings;
- external-only artifact path refs under the fixed runtime state root.

The planner binds these fields:

- `job_id`;
- `claim_token`;
- `prompt_envelope_hash`;
- `router_decision`;
- `adapter_ids`;
- `backend`;
- `base_model_id`;
- `base_model_path_ref`;
- `cache_policy`;
- bounded generation settings;
- external-only artifact path refs.

## Backend Boundary

Supported local backend ids are:

- `llama.cpp-c-api`;
- `flux-mlx-direct`.

Both supported backends require mmap/cache intent for disk-resident parameters:
`cache_policy.adapter_cache_mode` must be `mmap_lru`, `cache_policy.mmap` must
be `true`, and `cache_policy.eviction` must be `lru`.

The `base_model_path_ref` and all planned artifact paths must be
`external_runtime_state_ref` objects rooted at the fixed runtime state root.
The planner rejects repo-local model payload refs, mismatched
`runtime-state://` URIs, path traversal, payloads marked as present in the
repository, and artifact refs outside `artifacts/<job_id>/`.

## Generation Bounds

The generation settings are static invocation inputs, not execution commands.
They must match this exact field set:

- `max_new_tokens`: integer from 1 through 128;
- `temperature`: number from 0 through 2;
- `top_p`: number in `(0, 1]`;
- `seed`: unsigned 32-bit integer;
- `stop`: at most four strings, each at most 64 UTF-8 bytes.

The planner rejects unbounded or extra settings with
`generation_settings_out_of_bounds` or `generation_settings_invalid`.

## Output

The output record type is `runtime_backend_invocation_plan`.

Accepted plans report:

- `would_invoke`;
- deterministic `invocation_plan_hash`;
- deterministic `invocation_token`;
- the selected local backend adapter name;
- the exact bounded generation settings;
- the external artifact path refs that a future runner may write.

Rejected plans report `would_invoke: false` with structured
`blocked_reasons`. Common rejection codes include:

- `job_not_running`;
- `claim_token_mismatch`;
- `claim_snapshot_mismatch`;
- `prompt_envelope_hash_mismatch`;
- `prompt_envelope_job_mismatch`;
- `unsupported_backend`;
- `cache_policy_no_mmap_intent`;
- `non_external_payload_ref`;
- `fixed_root_mismatch`;
- `generation_settings_out_of_bounds`;
- `artifact_paths_invalid`.

Side effects are always zero: zero backend invocations, zero ledger appends,
zero artifact directories, zero external state mutations, zero model file
copies, zero downloads, and no generation.

The canonical tiny fixture is
`flux/tests/fixtures/runtime_server/job_backend_invocation_plan.fixture.json`.

## Validation

`flux/tests/validate_runtime_backend_invocation_plan.py` confirms:

- accepted plans for `llama.cpp-c-api` and `flux-mlx-direct`;
- exact binding to the 15.9 `claim_token` and claimed running snapshot;
- exact binding to the 15.11 `prompt_envelope_hash`;
- supported backend selection and mmap/cache intent;
- bounded generation settings;
- fixed-root external base-model and artifact refs;
- rejection of repo-local payload refs;
- deterministic `invocation_token` and `invocation_plan_hash`;
- input and fixture immutability;
- zero side effects;
- regression-gate registration.
