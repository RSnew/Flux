# 14.6 Flux MLX Direct Generate Backend Adapter

This task wraps the passed 14.5 direct-generate smoke report in the Flux
runtime envelope:

`Model.open -> attach_adapter -> generate -> detach_adapter`

Canonical input:

- `benchmarks/tiny_mlx_lora_direct_generate_smoke.json`
- External 14.1 MLX/HF safetensors base:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/flux_code_candidate_v1/hf_cache/hub/models--mlx-community--Qwen2.5-3B-Instruct-4bit/snapshots/4f83f8f146fdf28b512a06562b671d7af4fab457`
- External 14.2 MLX LoRA adapter directory:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`

Backend:

- Runtime backend name: `backend="flux-mlx-direct"`.
- Process command: `mlx_lm.generate`.
- This is a process-backed MLX bridge, not the llama.cpp C API backend and not
  an ADPT GGUF payload conversion.
- The generated response uses the standard Flux runtime envelope and adds a
  dedicated `mlx_lm` detail block.

Generation bounds:

- `--max-tokens 8`
- `--temp 0`
- `--seed 1`
- `--max-kv-size 128`
- `--verbose False`
- Offline Hugging Face environment variables are forced.

External run root:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/generation/flux_mlx_direct_backend_14_6`

Repository artifacts:

- Report: `benchmarks/tiny_mlx_lora_flux_backend_adapter.json`
- Runner: `flux/tests/run_tiny_mlx_lora_flux_backend_adapter.py`
- Validator: `flux/tests/validate_tiny_mlx_lora_flux_backend_adapter.py`

Safety constraints:

- No training rerun.
- No package installation.
- No model or dataset download.
- No adapter payload conversion.
- No GGUF payload creation.
- No large adapter artifact copy into the repository.
- No system-disk model writes.
