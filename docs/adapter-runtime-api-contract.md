# Adapter Runtime API Contract

This document defines the v0 Flux-facing runtime contract for disk-resident
ADPT adapters. The contract is intentionally small: Flux owns routing,
registry, mmap cache, telemetry, and benchmarks; the backend owns model
execution and LoRA attach once llama.cpp is available.

## Scope

The contract covers these operations:

- `Model.open(base_path)`
- `Adapter.open(path)`
- `Model.attach_adapter(adapter)`
- `Model.detach_adapter(adapter_id)`
- `Model.generate(prompt)`
- `Adapter.close()`

The v0 Python stub lives in `flux/tests/adpt_v1.py` and is a control-plane
contract test harness. It must not load a full model or materialize the full
adapter tensor payload in resident memory.

## Handles

`Model.open(base_path, base_model_id, backend)` returns a model handle when the
requested backend is available. `base_path` identifies the base GGUF or future
base-model package. `base_model_id` is the compatibility id used by ADPT
metadata field `base`.

`Adapter.open(path)` opens one `.adpt` package through `MMapAdapter`, validates
the ADPT v1 header, metadata, tensor index, and checksum, then exposes:

- `adapter_id`
- `domain`
- `status`
- `base_model_id`
- `rank`
- `dtype`
- mmap-backed package metadata

`Adapter.close()` must close the mmap and file descriptor. Closing an adapter
does not mutate registry state.

## Lifecycle

`Model.attach_adapter(adapter, scale)` verifies:

- the model backend is available;
- the adapter handle is open;
- `adapter.base_model_id == model.base_model_id`;
- `adapter.dtype` matches any already attached adapter dtype;
- `scale` is positive.

The operation records the attached adapter id and scale. A later attach of the
same adapter id replaces the active scale and moves that adapter to the newest
position in lifecycle JSON.

### Multi-Adapter Attach v0

The v0 runtime can attach at most two adapters to one model handle. Each adapter
keeps its own positive `scale`, and lifecycle JSON lists both adapters in active
order after the second attach. A third distinct adapter fails with
`adapter_limit_exceeded`. Reattaching one of the active adapter ids updates its
scale and moves it to the newest position without counting as a third adapter.

The v0 conflict policy is deliberately strict: every attached adapter must match
the model `base_model_id`, and every active adapter must use the same adapter
dtype. A base or adapter dtype mismatch fails with `incompatible_adapter`.

`Model.detach_adapter(adapter_id)` removes one active adapter. Detaching an
unknown adapter is a structured error.

`Model.generate(prompt, max_tokens)` requires a non-empty prompt and positive
token limit. The mock backend returns deterministic text and includes the
prompt hash plus currently attached adapters. A real backend will replace only
the text generation implementation; the response shape remains stable.

## Success Responses

Lifecycle operations return:

```json
{
  "ok": true,
  "operation": "Model.attach_adapter",
  "backend": "mock-adapter-runtime",
  "base_model_id": "qwen2.5-1.5b",
  "attached_adapters": [
    {
      "adapter_id": "security_stable_v1",
      "base_model_id": "qwen2.5-1.5b",
      "domain": "security",
      "dtype": "f16",
      "rank": 8,
      "scale": 0.75,
      "status": "stable"
    }
  ]
}
```

Generation responses return:

```json
{
  "ok": true,
  "operation": "Model.generate",
  "backend": "mock-adapter-runtime",
  "base_model_id": "qwen2.5-1.5b",
  "prompt_hash": "64 hex chars",
  "max_tokens": 16,
  "attached_adapters": [],
  "text": "backend response text"
}
```

## Structured Errors

All runtime contract failures cross process boundaries as:

```json
{
  "ok": false,
  "operation": "Model.open",
  "backend": "llama.cpp",
  "error": {
    "code": "backend_unavailable",
    "message": "llama.cpp backend is unavailable in this runtime contract stub",
    "retryable": false,
    "details": {
      "base_model_id": "qwen2.5-1.5b",
      "base_path": "/models/qwen2.5-1.5b.gguf",
      "required_backend": "llama.cpp"
    }
  }
}
```

Required error codes for v0:

- `backend_unavailable`
- `invalid_request`
- `adapter_closed`
- `adapter_not_attached`
- `incompatible_adapter`
- `adapter_limit_exceeded`

The Python stub raises `RuntimeAPIError`; callers that need transport JSON use
`RuntimeAPIError.to_json()`.

## Backend Semantics

The default backend name is `llama.cpp`. Until a local llama.cpp binding is
compiled and wired, `Model.open(..., backend="llama.cpp")` must fail with
`backend_unavailable`.

`mock-adapter-runtime` is the only v0 backend that is available by default. It
exists to validate lifecycle, benchmark, router, registry, and future C ABI
work without a model download.

## C ABI Mapping

The v0 ABI layer lives in:

- `flux/runtime/adapter_runtime_c_api.h`
- `flux/runtime/adapter_runtime_worker.c`

It maps:

- model handle pointer to `Model`;
- adapter handle pointer to `Adapter`;
- attach request to `adapter_id`, `scale`, `base_model_id`, `rank`, and `dtype`;
- generate request to prompt bytes, max token limit, and attached adapter ids;
- response JSON to the success or error envelope above.

The C ABI must preserve the same error `code`, `operation`, `backend`, and
`details` fields so benchmark and telemetry writers can compare mock and real
llama.cpp runs without schema changes.

`adapter_runtime_worker` is a minimal mock-backend worker. It proves the ABI
structs and function prototypes compile as C11 without requiring llama.cpp or a
model download. Real llama.cpp LoRA attach will replace the worker internals
behind the same handle/request/response boundary.

## llama.cpp LoRA Attach Prototype

The v0 llama.cpp LoRA attach prototype is exercised by
`flux/tests/llamacpp_lora_attach_prototype.py`. It runs
attach/generate/detach through the same `Model` and `Adapter` handles used by
the runtime contract, but marks the backend as `mock_llama_cpp_lora` when no
real llama.cpp backend is available.

The prototype requires ADPT metadata `runtime_bridge.kind:
external_gguf_lora`. The ADPT package remains mmap-backed control-plane state;
the future real backend resolves and verifies the referenced GGUF LoRA payload,
then performs llama.cpp LoRA init/set/free behind the same response envelope.

For real-reference ADPT fixtures, `runtime_bridge` also carries a
`base_model` object with model id, local GGUF path, byte size, and SHA-256.
The runtime contract resolves local LoRA/base paths and verifies their sizes
and hashes before attach. It rejects adapters when the ADPT `base`, bridge
`base_model.model_id`, or open model path does not match the model handle.

Until that real binding is compiled locally, `Model.open(...,
backend="llama.cpp")` continues to return `backend_unavailable`.
`mock-adapter-runtime` is the explicit mock backend marker for benchmark and
lifecycle validation.
