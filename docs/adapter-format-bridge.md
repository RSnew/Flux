# Adapter Format Bridge

Task 4.4 chooses the v0 bridge from ADPT packages to runtime attach.

## Decision

ADPT v1 does not embed GGUF LoRA bytes in the canonical package. The v0 runtime
bridge references an external GGUF LoRA payload from ADPT metadata:

- `runtime_bridge.kind`: `external_gguf_lora`
- `runtime_bridge.backend`: `llama.cpp`
- `runtime_bridge.uri`: URI or path for the backend-native GGUF LoRA payload
- `runtime_bridge.sha256`: expected payload digest
- `runtime_bridge.bytes`: optional expected GGUF LoRA byte size
- `runtime_bridge.payload`: `gguf_lora`
- `runtime_bridge.base_model`: optional object for real local attach, with
  `model_id`, `uri`, `sha256`, `bytes`, and payload `gguf_base`

ADPT keeps the stable control-plane surface: metadata, registry status,
routing, mmap lifecycle, cache accounting, checksums, and benchmark telemetry.
The backend-native payload remains outside the ADPT tensor section so a real
llama.cpp worker can attach it without forcing the control plane to understand
every GGUF LoRA tensor layout detail.

## Prototype Path

The checked-in `security_stable_v1.adpt` fixture includes a legacy
`runtime_bridge` that points at `fixture://gguf-lora/security_stable_v1.gguf`.
The referenced payload is not present in this repo; the `mock-adapter-runtime`
accepts the bridge metadata and preserves it in attach/generate lifecycle JSON.

Task 8.5 adds `law_tinyllama_real_lora_v1.adpt`, a real-reference ADPT fixture
that still does not embed the GGUF LoRA bytes. Its metadata points at the
external TinyLlama base GGUF and GGUF LoRA files acquired in Phase 8.4 and
records their exact byte sizes plus SHA-256 hashes. The runtime contract now
resolves those local paths, verifies both hashes before attach, and rejects
base-model id or base-path mismatches.

Real llama.cpp wiring must:

1. Resolve `runtime_bridge.uri` to a local GGUF LoRA file.
2. Verify the LoRA file byte size and SHA-256 when local metadata is present.
3. Resolve `runtime_bridge.base_model.uri` when present, then verify byte size
   and SHA-256.
4. Reject adapters whose ADPT `base`, bridge `base_model.model_id`, or open
   model path does not match the requested model.
5. Attach the GGUF LoRA through the backend lifecycle boundary.
6. Detach/free the backend adapter without closing the ADPT mmap cache entry.

## Non-Goals

This bridge does not convert ADPT tensor bytes into llama.cpp in-memory adapter
structures yet. It also does not define a multi-payload bundle format. Those
paths stay behind later tasks once the external GGUF LoRA path is stable.
