# Native Generate Benchmark Guardrail

Task: 11.4 Native Generate Benchmark Guardrail.

This guardrail tracks the Flux-facing `backend="llama.cpp-c-api"` native
generation path. It is not a CLI fallback benchmark. The runner records a fresh
native C API `Model.generate` sample and compares it with existing Phase 9 CLI,
Phase 10 C API attach/detach, and Phase 11 native generate baseline JSON.

## Artifact Contract

- Runner: `flux/tests/run_llamacpp_c_api_native_generate_benchmark_guardrail.py`
- Validator: `flux/tests/validate_llamacpp_c_api_native_generate_benchmark_guardrail.py`
- Default output: `benchmarks/c_api_native_generate_benchmark_guardrail.json`
- Schema: `docs/native-generate-benchmark-guardrail.schema.json`

The benchmark row schema is stable for v1 and includes:

- `load_ms`
- `attach_ms`
- `prompt_decode_ms`
- `first_token_ms`
- `generate_ms`
- `total_generation_ms`
- `detach_ms`
- `rss_mib`
- `mapped_mib`
- `tokens_per_second`

Rows that cannot produce a generation metric, such as Phase 10 attach/detach,
must still include the field with `null` rather than omitting it.

## Hard Failures

The 11.4 validator fails only for structural or safety regressions:

- invalid schema shape or missing required fields;
- current row backend is not `llama.cpp-c-api`;
- current native generation is not enabled;
- current C API detail contains `llama-cli`, `llama_cpp_cli`, or a fallback
  backend;
- token budget is not bounded to `1..8`;
- generated token count is zero or exceeds the request;
- detach does not leave an empty adapter state;
- required resource fields are missing or use impossible units;
- TinyLlama/Law fixture paths move outside the approved model-fixtures roots.

## Soft Guardrails

Performance thresholds are observational in this phase. The JSON records
baseline ratios and `soft_observations`, but the validator does not fail only
because a local run is slower or faster.

Initial soft thresholds:

- load warning ratio: `4.0x`;
- attach warning ratio: `4.0x`;
- first-token warning ratio: `4.0x`;
- total-generation warning ratio: `5.0x`;
- RSS warning ratio: `1.75x`;
- mapped MiB warning delta: `16 MiB`;
- tokens/sec warning floor ratio: `0.25x`.

These values are intentionally loose. They protect the schema and resource
units now, while leaving hard performance SLOs for a later phase with repeated
samples and machine-specific baselines.
