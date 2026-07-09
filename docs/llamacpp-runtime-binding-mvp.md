# llama.cpp Runtime Binding MVP

Task id: 9.1 Runtime Binding Boundary.

## Scope

The Phase 9 MVP exposes a real llama.cpp-backed path through the existing
Flux-facing runtime contract:

- `Model.open(base_path, base_model_id, backend="llama.cpp-cli")`
- `Adapter.open(path)`
- `Model.attach_adapter(adapter, scale)`
- `Model.generate(prompt, max_tokens)`
- `Model.detach_adapter(adapter_id)`

The first real backend may be process-scoped and call `llama-cli`. It must keep
the same handle, response, error, benchmark, and detach semantics that the
future in-process llama.cpp C API backend will use.

## Artifact Boundary

Phase 9 reuses the Phase 8 TinyLlama fixture pair only. Runtime code must not
download model artifacts and must not place model files on the system disk. The
approved fixture roots remain:

- `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`
- `/Volumes/Mac/2T训练ai计划/model-fixtures`

The ADPT package remains the control-plane artifact. It stores metadata,
registry state, routing information, checksum coverage, and the
`runtime_bridge` reference. It does not embed GGUF base-model or GGUF LoRA
bytes.

Before any backend launch, the runtime resolves and verifies:

- `runtime_bridge.kind == "external_gguf_lora"`
- `runtime_bridge.backend == "llama.cpp"`
- `runtime_bridge.payload == "gguf_lora"`
- `runtime_bridge.uri`, `runtime_bridge.bytes`, and `runtime_bridge.sha256`
- `runtime_bridge.base_model.model_id`
- `runtime_bridge.base_model.uri`, `runtime_bridge.base_model.bytes`, and
  `runtime_bridge.base_model.sha256`

The open model `base_model_id` and `base_path` must match the ADPT `base` and
`runtime_bridge.base_model` metadata. LoRA and base GGUF SHA-256 checks happen
before process launch or in-process attach.

## Backend Operation Matrix

| Operation | `llama.cpp-cli` MVP | Future in-process C API |
| --- | --- | --- |
| `Model.open` | Validate the base path argument, record `base_model_id`, backend name, and command defaults. The backend may defer process start until `generate`. | Call `llama_backend_init`, load the GGUF with `llama_model_load_from_file`, set `use_mmap`, then create a `llama_context` with `llama_init_from_model`. |
| `Adapter.open` | Open the `.adpt` package through `MMapAdapter`; expose normalized `runtime_bridge`. No GGUF bytes are copied into ADPT memory. | Same ADPT mmap path. Native adapter handles are separate from ADPT mmap handles. |
| `Model.attach_adapter` | Resolve the local GGUF LoRA and base GGUF paths, verify bytes and SHA-256, validate base compatibility, then record the adapter and scale. Actual attach occurs when the `llama-cli` process starts. | Call `llama_adapter_lora_init(model, lora_path)`, then `llama_set_adapters_lora(ctx, adapters, n_adapters, scales)`. |
| `Model.generate` | Build a deterministic `llama-cli` command with `-m`, `--mmap`, `--lora`, `--single-turn`, `--offline`, prompt, token limit, and selected adapter scale. Capture generated text, timings, RSS, mapped MiB, and the exact command. | Tokenize, decode, sample, and return text in-process while preserving the same response envelope and benchmark fields. |
| `Model.detach_adapter` | Clear the model handle's attached adapter state. Since `llama-cli` is process-scoped, detach is a contract-level state transition after the generation process exits. | Update the context adapter list with `llama_set_adapters_lora`; free any removed `llama_adapter_lora` handle when it is no longer attached. |

Task 9.2 implements the `llama.cpp-cli` command construction path as a backend
adapter helper. It resolves the attached ADPT `external_gguf_lora` bridge,
verifies LoRA and base GGUF byte counts plus SHA-256 hashes, enforces the
approved `/Volumes/*/model-fixtures` roots, and returns the deterministic
`llama-cli` argv without launching generation. Task 9.3 will use the same
prepared command path for the real Model API smoke.

## Response Contract

Success responses keep the existing runtime envelope:

- `ok`
- `operation`
- `backend`
- `base_model_id`
- `attached_adapters`

Generation responses additionally keep:

- `prompt_hash`
- `max_tokens`
- `text`

Each attached adapter entry includes `adapter_id`, `base_model_id`, `domain`,
`dtype`, `rank`, `scale`, `status`, and normalized `runtime_bridge`.

## Detach Semantics

`Model.detach_adapter(adapter_id)` must:

- return `adapter_not_attached` for unknown adapter ids;
- remove only the requested adapter from model state;
- return `attached_adapters: []` after the final adapter is detached;
- leave the ADPT mmap/cache entry open until `Adapter.close()` or cache
  eviction;
- never delete or mutate external GGUF artifacts;
- free only backend-native LoRA handles in the future C API backend.

The process backend has no persistent llama.cpp adapter handle to free after
`llama-cli` exits, but it must still expose the same detach lifecycle JSON.

## Benchmark Boundary

Phase 9 real backend records must remain compatible with benchmark JSON v1 and
include at least:

- `load_ms`
- `mmap_ms`
- `attach_ms`
- `first_token_ms`
- `generate_ms`
- `detach_ms`
- `cache_hit`
- `cache_items`
- `mapped_mib`
- `rss_mib`
- `backend`
- `base_model_id`
- `prompt_hash`
- `ok`

The `llama.cpp-cli` backend may report attach time as part of process startup,
but the benchmark must explain that timing granularity and keep the field
present. `mapped_mib` counts the verified GGUF base plus GGUF LoRA bytes for
real runs, while ADPT mmap/cache accounting remains separate control-plane
telemetry.

## Error Boundary

Metadata and path verification failures must occur before launching
`llama-cli`. Phase 9.4 owns the full negative matrix, but the boundary reserves
stable codes for missing files, hash mismatch, size mismatch, base-model id
mismatch, base path mismatch, unsupported bridge kind, invalid request,
backend unavailable, and process failure.

Task 9.4 validates that missing LoRA files, wrong LoRA hashes, wrong base
paths, wrong base hashes, incompatible model ids, and unsupported bridge kinds
return structured errors during `Model.attach_adapter`, before any
`llama-cli` command is built or launched.

## Current Real Fixture

The first real-reference ADPT fixture is:

- `flux/tests/fixtures/adapters/candidate/law_tinyllama_real_lora_v1.adpt`

It references the Phase 8 TinyLlama base GGUF and GGUF LoRA files and matches
base model id `tinyllama-1.1b-chat-v1.0.Q2_K` in
`benchmarks/real_llama_lora_attach_smoke.json`. Phase 9 must reuse this pair
until a manager explicitly approves another fixture.
