# 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight

This task uses the 14.3 bridge decision report as the canonical input. It does
not retrain, install packages, download models or data, run generation, copy
large adapter artifacts into the repository, create a GGUF payload, or create
an unsupported ADPT package.

## Input

- 14.3 bridge decision report:
  `benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json`
- 14.2 external MLX LoRA safetensors adapter:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapters.safetensors`
- 14.2 adapter config:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapter_config.json`
- 14.1 selected local MLX/HF safetensors base:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`

## Local Options

The current ADPT llama.cpp path remains GGUF-only for LoRA attach. A local
safetensors-to-GGUF-LoRA converter would be the direct way to produce an
`external_gguf_lora` payload, but this preflight did not find a validated local
converter or a conversion smoke proving attach through the current llama.cpp C
API backend.

The external MLX environment selected in 14.1 is still local and offline
usable. Its `mlx_lm.generate` command exposes `--model`, `--adapter-path`,
`--prompt`, `--max-tokens`, `--temp`, `--seed`, and `--max-kv-size`, which are
enough for a bounded direct-generation smoke against the existing external base
and 14.2 adapter directory.

## Decision

The selected next path is `selected_next_path`:
`flux_mlx_direct_safetensors_generate_backend`.

This does not create a runtime-compatible llama.cpp payload. It selects the
smallest local implementation path that can make the 14.2 safetensors adapter
runtime-usable without conversion: a bounded MLX direct generate smoke, then a
Flux backend adapter if the smoke passes.

The bounded command template is recorded in
`benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`. It uses only local
paths on the external 2T plan volume, forces Hugging Face offline mode, caps
generation to 8 tokens, fixes seed and temperature, and avoids prompt-cache
file writes.

## Outputs

- Preflight report:
  `benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`
- Runner:
  `flux/tests/run_tiny_mlx_lora_runtime_payload_preflight.py`
- Validator:
  `flux/tests/validate_tiny_mlx_lora_runtime_payload_preflight.py`

Next after read-only test-agent pass: `14.5 Tiny MLX LoRA Direct Generate Smoke`.
