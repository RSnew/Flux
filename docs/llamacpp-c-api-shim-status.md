# llama.cpp C API Shim Status

Task id: 9.5 llama.cpp C API Shim Feasibility Probe.

## Status

Feasible on this machine. Homebrew provides llama.cpp headers, libraries, and
pkg-config metadata, and the compile probe passes without loading a model.

## Discovered Files

| Item | Path | Status |
| --- | --- | --- |
| `llama-cli` | `/opt/homebrew/opt/llama.cpp/bin/llama-cli` | available |
| `llama.h` | `/opt/homebrew/opt/llama.cpp/include/llama.h` | available |
| `libllama` | `/opt/homebrew/opt/llama.cpp/lib/libllama.dylib` | available |
| pkg-config | `/opt/homebrew/opt/llama.cpp/lib/pkgconfig/llama.pc` | available |
| `ggml.h` dependency | `/opt/homebrew/Cellar/ggml/0.10.2/include/ggml.h` | available |
| `libggml` dependency | `/opt/homebrew/Cellar/ggml/0.10.2/lib/libggml.dylib` | available |

Installed package version: `0.0.9010`.

`pkg-config --variable=prefix llama` resolves to
`/opt/homebrew/Cellar/llama.cpp/9010`, with:

- `/opt/homebrew/Cellar/llama.cpp/9010/include/llama.h`
- `/opt/homebrew/Cellar/llama.cpp/9010/lib/libllama.dylib`
- `/opt/homebrew/Cellar/llama.cpp/9010/lib/pkgconfig/llama.pc`

## Required Symbols

The in-process backend needs these llama.cpp C API symbols behind the existing
Flux runtime contract:

| Contract step | llama.cpp symbols |
| --- | --- |
| backend lifetime | `llama_backend_init`, `llama_backend_free` |
| `Model.open` | `llama_model_default_params`, `llama_model_load_from_file`, `llama_context_default_params`, `llama_init_from_model` |
| model/context close | `llama_free`, `llama_model_free` |
| `Model.attach_adapter` | `llama_adapter_lora_init`, `llama_set_adapters_lora` |
| `Model.detach_adapter` | `llama_set_adapters_lora`, `llama_adapter_lora_free` |

`Model.open` must set `llama_model_params.use_mmap = true` and leave
`use_mlock = false` for the disk-resident runtime path unless a later benchmark
proves a tighter policy. ADPT mmap/cache ownership stays outside llama.cpp.

## Probe

Probe source:

- `flux/runtime/llamacpp_c_api_probe.c`

Validation command:

```bash
python3 flux/tests/validate_llamacpp_c_api_shim_probe.py
```

The validator compiles and links the probe with:

```bash
cc -std=c11 -Wall -Wextra -Werror flux/runtime/llamacpp_c_api_probe.c \
  $(pkg-config --cflags --libs llama ggml)
```

The validator builds the probe binary in a system temporary directory by
default, not under `flux/build`, so a read-only test agent can rerun it without
mutating tracked, untracked, or ignored repo files. For local diagnostics, set
`LLAMACPP_C_API_PROBE_BUILD_DIR=/path/to/build-dir` to keep the compiled probe.

`llama.pc` does not provide the transitive `ggml.h` include path on this
installation, so the probe deliberately requests both `llama` and `ggml` from
pkg-config.

The probe references the required symbols and prints the default mmap/context
settings. It does not open the TinyLlama fixture, does not attach a real LoRA,
and does not run generation.

## If This Becomes Blocked

If the Homebrew package moves or is removed, restore this path with:

```bash
brew install llama.cpp
pkg-config --cflags --libs llama ggml
```

Expected replacement paths are a `llama.h`, a `libllama` shared library, and a
`llama.pc` file under a non-system Homebrew prefix such as
`/opt/homebrew/opt/llama.cpp`.
