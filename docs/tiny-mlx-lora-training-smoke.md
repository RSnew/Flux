# 14.2 Tiny MLX LoRA Training Smoke

This step performs the first real, bounded adapter training smoke for the
2T disk-resident parameter pool.

It uses `benchmarks/tiny_lora_training_preflight.json` as the canonical preflight
input. The runner does not rediscover the backend or choose another base model.
If the preflight decision is blocked or no longer selects the local MLX path,
the smoke must fail before training starts.

## Inputs

- Preflight: `benchmarks/tiny_lora_training_preflight.json`.
- Dataset: the 13.2 source-gated tiny training pack only:
  `flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json`.
- Backend: the external MLX virtual environment selected by 14.1.
- Base model: the local MLX/HF safetensors snapshot selected by 14.1.

The inference-only GGUF fixtures remain runtime-only. They must not be used as
trainable base formats for this MLX smoke.

## External Run Root

All generated training data, Hugging Face caches, logs, candidate manifest, and
adapter outputs stay under the external run root:

`/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2`

The runner materializes:

- `mlx_data/train.jsonl` from the 13.2 train split.
- `mlx_data/valid.jsonl` from the 13.2 eval split.
- `mlx_data/test.jsonl` from the 13.2 eval split.
- `mlx_data/manifest.json` with source pack hashes and materialized split
  hashes.

The MLX files use prompt/completion JSONL because MLX-LM supports prompt
masking for that format.

## Bounded Command

The command comes from the 14.1 preflight decision and must keep:

- `--iters 1`
- `--batch-size 1`
- `--max-seq-length 128`
- `--num-layers 1`
- `--val-batches 1`
- `--save-every 1`

offline Hugging Face environment variables are required:

- `HF_HUB_OFFLINE=1`
- `HF_DATASETS_OFFLINE=1`
- `TRANSFORMERS_OFFLINE=1`

`HF_HOME`, `HF_HUB_CACHE`, and `TRANSFORMERS_CACHE` must point under the
external run root.

## Outputs

- Repo report: `benchmarks/tiny_mlx_lora_training_smoke.json`.
- External candidate training manifest:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate_training_manifest.json`.
- Adapter output directory:
  `/Volumes/Mac/2T训练ai计划/adapter-runtime/training/tiny_lora_smoke_14_2/candidate/mlx_qwen2_5_3b_source_gated_smoke`.
- Validator: `flux/tests/validate_tiny_mlx_lora_training_smoke.py`.

The candidate training manifest records the source-gated pack hashes, preflight
report hash, local base model path, MLX versions, command, offline environment,
bounded training settings, output artifact hashes, and adapter output directory.

## Safety Checks

The validator confirms:

- no package installation markers are present;
- no model or dataset download APIs are used;
- the command uses the selected local base path, not a remote model id;
- all training data and adapter artifacts are under the external run root;
- no system disk model write target is reported;
- materialized rows derive exactly from the 13.2 source-gated pack;
- the regression gate includes the 14.2 check.

## Next

After the read-only test agent passes 14.2, the next mainline task is
14.3 Tiny MLX LoRA Candidate Runtime Bridge: inspect the generated MLX adapter
and define the smallest safe path to package or reference it for the
disk-resident ADPT/runtime flow without retraining or downloading anything.
