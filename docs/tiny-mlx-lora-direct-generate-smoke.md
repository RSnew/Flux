# 14.5 Tiny MLX LoRA Direct Generate Smoke

This task uses the 14.4 runtime-compatible payload preflight report as the
canonical input. It does not retrain, install packages, download models or
data, convert adapter payloads, copy large adapter artifacts into the
repository, create a GGUF payload, or replace the selected 14.1/14.2 base.

## Input

- 14.4 runtime-compatible payload preflight report:
  `benchmarks/tiny_mlx_lora_runtime_payload_preflight.json`
- Selected backend option: `flux_mlx_direct_safetensors_generate_backend`
- Local MLX/HF safetensors base:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`
- External 14.2 adapter directory:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`

## Smoke Command

The smoke calls the external MLX virtual environment selected in 14.1:

`mlx_lm.generate --model <local-base> --adapter-path <14.2-adapter-dir> --prompt <tiny-prompt> --max-tokens 8 --temp 0 --seed 1 --max-kv-size 128`

The command is run with a timeout, `HF_HUB_OFFLINE=1`,
`HF_DATASETS_OFFLINE=1`, and `TRANSFORMERS_OFFLINE=1`. Runtime logs, Hugging
Face cache paths, temporary files, and home/cache directories are under the
external run root:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5`

## Outputs

- Smoke report:
  `benchmarks/tiny_mlx_lora_direct_generate_smoke.json`
- External runtime run manifest:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5/runtime_run_manifest.json`
- External generation log:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/tiny_mlx_lora_direct_generate_14_5/logs/mlx_lora_direct_generate_smoke.log`
- Runner:
  `flux/tests/run_tiny_mlx_lora_direct_generate_smoke.py`
- Validator:
  `flux/tests/validate_tiny_mlx_lora_direct_generate_smoke.py`

This is a runtime/backend smoke only. It proves whether the existing MLX LoRA
safetensors adapter can be attached by the local MLX path for generation. It is
not an ADPT GGUF payload conversion and not large-scale training.

Next after read-only test-agent pass: `14.6 Flux MLX Direct Generate Backend Adapter`.
