# 14.3 Tiny MLX LoRA Candidate Runtime Bridge

This task uses the 14.2 tiny MLX LoRA candidate output as the canonical input.
It performs no retraining, package installation, model download, data download,
or selected-base replacement.

## Input

- 14.2 report: `benchmarks/tiny_mlx_lora_training_smoke.json`
- 14.2 external candidate manifest:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`
- Primary MLX LoRA safetensors adapter:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapters.safetensors`
- Adapter config:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke/adapter_config.json`

## Decision

The 14.2 artifact is a valid tiny MLX LoRA safetensors candidate. It records
LoRA rank 8, one tuned layer from the smoke configuration, and the local
Qwen2.5-3B-Instruct-4bit MLX/HF safetensors base selected by 14.1.

The current ADPT runtime bridge is not yet able to attach that artifact
directly. Existing runtime attach/generate support is built around the ADPT
`runtime_bridge.kind=external_gguf_lora` path for llama.cpp. The native
generation backend expects a GGUF base and a GGUF LoRA payload. The 14.2
payload is an MLX LoRA safetensors file and the selected base is an MLX/HF
safetensors snapshot.

Therefore the smallest safe bridge path is blocked until one of these runtime
prerequisites is available:

- an offline, locally validated MLX LoRA safetensors to llama.cpp GGUF LoRA
  converter, after which ADPT can reference the converted external GGUF LoRA;
- or a Flux MLX generation backend that can attach the existing safetensors
  adapter directly while preserving the disk-resident external artifact model.

No ADPT reference package is produced in this round because creating a package
that claims direct current-runtime attachability would hide the missing
converter/backend prerequisite.

## Outputs

- Bridge report: `benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json`
- Runner: `flux/tests/run_tiny_mlx_lora_candidate_runtime_bridge.py`
- Validator: `flux/tests/validate_tiny_mlx_lora_candidate_runtime_bridge.py`

Next after read-only test-agent pass: `14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight`.
