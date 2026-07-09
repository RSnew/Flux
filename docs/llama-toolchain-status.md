# llama.cpp Toolchain Status

Task id: 8.3 llama.cpp Toolchain Check.

## Located Tools

| tool | path | status |
| --- | --- | --- |
| `llama-cli` | `/opt/homebrew/bin/llama-cli` | available |
| `llama-server` | `/opt/homebrew/bin/llama-server` | available |
| `llama-quantize` | `/opt/homebrew/bin/llama-quantize` | available |

Observed version:

```text
version: 9010 (d05fe1d7d)
built with AppleClang 21.0.0.21000099 for Darwin arm64
```

`llama-cli --help` exposes both `--mmap` and `--lora`, so the installed CLI can
exercise the desired disk-mapped base model plus runtime LoRA attach path.

## Cache And Storage Rule

Do not use the system disk for model downloads. Before any `llama-cli -hf` or
Hugging Face based acquisition command, set an external/project cache path:

```sh
export LLAMA_CACHE=/Volumes/Mac/2T训练ai计划/model-fixtures/llama-cache
export HF_HOME=/Volumes/Mac/2T训练ai计划/model-fixtures/hf-home
export HF_HUB_CACHE=/Volumes/Mac/2T训练ai计划/model-fixtures/hf-cache
```

If `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures` is preferred and mounted,
use the same subdirectory names under that root.

## Validation Command

```sh
llama-cli --help
python3 flux/tests/validate_real_llama_phase8.py
```

Validation result on 2026-07-08: `llama-cli --help` ran successfully and
reported `--mmap`, `--no-mmap`, `--lora`, and `--lora-scaled`.
