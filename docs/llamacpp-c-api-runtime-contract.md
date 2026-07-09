# llama.cpp C API Runtime Contract

Task id: 10.1 C API Runtime Shim Contract.

## Scope

Phase 10 adds an in-process backend named `llama.cpp-c-api` behind the same
Flux-facing envelope validated in Phase 9:

- `Model.open(base_path, base_model_id, backend="llama.cpp-c-api")`
- `Adapter.open(path)`
- `Model.attach_adapter(adapter, scale)`
- `Model.generate(prompt, max_tokens)`
- `Model.detach_adapter(adapter_id)`
- `Adapter.close()`

Flux continues to own registry lookup, routing, ADPT validation, mmap cache
accounting, benchmark writing, and structured error envelopes. The C API
backend owns only llama.cpp backend lifetime, model/context handles, native
LoRA handles, decode/sampling, and native cleanup.

## Model Handle Lifetime

`Model.open` creates one process-local model handle with:

- `backend == "llama.cpp-c-api"`
- normalized `base_path`
- `base_model_id`
- `struct llama_model * model`
- `struct llama_context * ctx`
- an ordered table of attached native LoRA handles
- per-handle metrics and last-error state

The process calls `llama_backend_init` before opening the first native model
handle and calls `llama_backend_free` only after the last native model handle
has been closed. A later implementation may reference-count backend lifetime,
but no model/context/adapter pointer may outlive backend shutdown.

`Model.open` must load the GGUF with:

- `llama_model_default_params`
- `llama_model_params.use_mmap = true`
- `llama_model_params.use_mlock = false`
- `llama_model_load_from_file`
- `llama_context_default_params`
- `llama_init_from_model`

The disk-resident runtime depends on `use_mmap=true` and `use_mlock=false`.
Pinning full model weights in RAM is out of scope for this path unless a later
benchmark task explicitly changes the policy.

## Adapter Handle Lifetime

`Adapter.open(path)` remains the ADPT mmap path from earlier phases. It opens
the `.adpt` package through `MMapAdapter`, validates header/checksum/metadata,
and normalizes `runtime_bridge`; it does not copy GGUF LoRA bytes into memory.

For the native backend, `Model.attach_adapter` derives a backend-native adapter
from the already-open ADPT handle. The ADPT bridge must verify:

- `runtime_bridge.kind == "external_gguf_lora"`
- `runtime_bridge.backend == "llama.cpp"`
- `runtime_bridge.payload == "gguf_lora"`
- `runtime_bridge.uri`
- `runtime_bridge.bytes`
- `runtime_bridge.sha256`
- `runtime_bridge.base_model.model_id`
- `runtime_bridge.base_model.uri`
- `runtime_bridge.base_model.bytes`
- `runtime_bridge.base_model.sha256`

The open model's `base_model_id` and `base_path` must match both ADPT metadata
field `base` and `runtime_bridge.base_model`. LoRA and base GGUF byte counts
and SHA-256 hashes are verified before any native LoRA handle is created.

The native adapter handle contains:

- ADPT `adapter_id`
- scale
- owning model handle pointer
- bridge LoRA path
- `struct llama_adapter_lora * lora`
- attach state

`Adapter.close()` closes only the ADPT mmap/file descriptor. Native LoRA
handles are owned by the model handle and are released by detach/model cleanup.

## Attach And Detach Semantics

`Model.attach_adapter(adapter, scale)` verifies the same Phase 9 compatibility
rules: open adapter handle, positive scale, matching `base_model_id`, matching
dtype across active adapters, and the current multi-adapter limit.

For one or more active adapters the C API backend uses:

- `llama_adapter_lora_init(model, lora_path)` for each newly attached LoRA
- `llama_set_adapters_lora(ctx, adapters, n_adapters, scales)` after the active
  ordered adapter list changes

Reattaching the same ADPT id updates scale and active order without duplicating
the native LoRA handle. Attaching a distinct adapter beyond the configured
limit fails before changing llama.cpp state.

`Model.detach_adapter(adapter_id)` removes only the requested adapter. After
removal it calls `llama_set_adapters_lora(ctx, adapters, n_adapters, scales)`
with the remaining active list. Detaching the last adapter calls
`llama_set_adapters_lora(ctx, NULL, 0, NULL)` and returns
`attached_adapters: []`. Unknown ids fail with `adapter_not_attached`.

## Generate Contract

`Model.generate(prompt, max_tokens)` keeps the Phase 9 response shape and adds
native metrics without changing router/cache callers:

```json
{
  "ok": true,
  "operation": "Model.generate",
  "backend": "llama.cpp-c-api",
  "base_model_id": "tinyllama-1.1b-chat-v1.0.Q2_K",
  "prompt_hash": "64 hex chars",
  "max_tokens": 8,
  "attached_adapters": [],
  "text": "decoded text",
  "metrics": {
    "first_token_ms": 0.0,
    "generate_ms": 0.0,
    "tokens_prompt": 0,
    "tokens_generated": 0
  }
}
```

The minimal native generation path is:

- `llama_model_get_vocab`
- `llama_tokenize`
- `llama_batch_get_one`
- `llama_decode`
- `llama_sampler_chain_default_params`
- `llama_sampler_chain_init`
- `llama_sampler_chain_add`
- `llama_sampler_init_greedy` for deterministic smoke tests
- `llama_sampler_sample`
- `llama_sampler_accept`
- `llama_token_to_piece`
- `llama_sampler_free`

Later sampling policies may add top-k/top-p/temperature samplers, but the first
smoke path must remain deterministic.

## Metrics

The benchmark record remains compatible with benchmark JSON v1 and must include
these fields for C API runs:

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

C API detailed metrics may additionally include `backend_init_ms`,
`model_load_ms`, `context_init_ms`, `tokens_prompt`, `tokens_generated`,
`decode_tokens_per_s`, and native return codes. `mapped_mib` counts verified
GGUF base plus LoRA bytes together with ADPT mmap/cache accounting, matching
the Phase 9 benchmark convention.

## Error Mapping

All failures return the existing structured envelope:

```json
{
  "ok": false,
  "operation": "Model.attach_adapter",
  "backend": "llama.cpp-c-api",
  "error": {
    "code": "adapter_attach_failed",
    "message": "llama_set_adapters_lora failed",
    "retryable": false,
    "details": {}
  }
}
```

Stable codes shared with previous phases:

- `backend_unavailable`
- `invalid_request`
- `adapter_closed`
- `adapter_not_attached`
- `incompatible_adapter`
- `adapter_limit_exceeded`

C API specific codes:

- `backend_init_failed`
- `model_open_failed`
- `context_create_failed`
- `adapter_bridge_invalid`
- `adapter_load_failed`
- `adapter_attach_failed`
- `generate_failed`
- `native_decode_failed`
- `native_sampling_failed`
- `native_cleanup_failed`

Mapping rules:

- missing base or LoRA file, byte mismatch, SHA-256 mismatch, unsupported
  bridge kind, base path mismatch, and base id mismatch fail before native
  model or adapter calls mutate state;
- `llama_model_load_from_file == NULL` maps to `model_open_failed`;
- `llama_init_from_model == NULL` maps to `context_create_failed`;
- `llama_adapter_lora_init == NULL` maps to `adapter_load_failed`;
- non-zero `llama_set_adapters_lora` maps to `adapter_attach_failed`;
- negative tokenization, decode, or piece conversion maps to `generate_failed`
  or the more specific native code above.

## Cleanup Order

Cleanup must be deterministic on both success and failure paths:

1. Stop generation and release any sampler with `llama_sampler_free`.
2. Clear active LoRA state with `llama_set_adapters_lora(ctx, NULL, 0, NULL)`
   when a context exists.
3. Free each native LoRA with `llama_adapter_lora_free`.
4. Free the context with `llama_free`.
5. Free the model with `llama_model_free`.
6. Close ADPT mmap handles through `Adapter.close()` or cache eviction.
7. Call `llama_backend_free` only after no native model handles remain.

Every cleanup function must tolerate partially initialized handles. Double
detach/free attempts return structured errors or no-op cleanup, never use freed
native pointers.

## read-only Test Constraints

10.1 validators inspect documentation, local headers, and checked-in ADPT
metadata only. 10.2 build validators compile into a system temporary directory
by default and leave tracked, untracked, and ignored repo status unchanged.
Phase 10 must reuse the approved TinyLlama base and Law LoRA fixture pair from
Phase 8; it must not download model artifacts and must not place model files on
the system disk.
