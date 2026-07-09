# 14.1 Tiny LoRA Training Preflight

This preflight is the handoff between the source-gated data work and the first
real tiny adapter training smoke. It does not train, install packages, download
models, download datasets, or write model files to the system disk.

## Scope

The machine-readable report is
`benchmarks/tiny_lora_training_preflight.json`. It records:

- available training backends: MLX, PEFT/Transformers, llama.cpp finetune, and
  existing project training scripts;
- local model inventory under `/Volumes/Mac/2T训练ai计划` and
  `/Volumes/RSnew_HardDisk/2T训练ai计划`;
- a strict distinction between inference-only GGUF runtime fixtures and a
  trainable base format;
- historical adapter training artifacts, kept inventory-only;
- validation of the 13.2 source-gated tiny training pack;
- the selected next training path or blocked prerequisites.

## Current Decision

The selected next path is `mlx_lm_lora_external_venv_local_qwen2_5_3b_4bit`.
It uses the external MLX virtual environment under
`/Volumes/Mac/2T训练ai计划/adapter-runtime/.venv-mlx` and the local
MLX/HF safetensors snapshot for `mlx-community/Qwen2.5-3B-Instruct-4bit`.

The approved TinyLlama GGUF base and GGUF LoRA remain inference-only GGUF
runtime fixtures. They are not a trainable base format for this MLX path and
are not selected for training.

The 13.2 source-gated tiny training pack is the required dataset input. The
next task should materialize an MLX data directory from that pack only, under an
external run root, then run a one-iteration bounded LoRA smoke.

## Safety Contract

- no package installation;
- no model or dataset download;
- no web scraping;
- no large-scale training;
- no model writes to `/System/Volumes/Data` or `/Users`;
- future adapter outputs must go under the external 2T plan volumes;
- historical LoRA artifacts are audit inputs only, not training inputs.

## Next Task

`14.2 Tiny MLX LoRA Training Smoke` should:

- derive `train.jsonl`, `valid.jsonl`, and optional `test.jsonl` only from the
  13.2 source-gated pack;
- run `mlx_lm.lora` from the external venv with `--iters 1`, `--batch-size 1`,
  `--max-seq-length 128`, `--num-layers 1`, offline Hugging Face environment
  variables, and an external adapter output directory;
- emit a candidate training manifest and tiny adapter artifact only after the
  smoke run succeeds.
