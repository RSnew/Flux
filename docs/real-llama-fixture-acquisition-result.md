# Real llama.cpp Fixture Acquisition Result

Task id: 8.4 prerequisite fixture acquisition.

## Result

The TinyLlama real llama.cpp fixture pair was downloaded to the approved
external model fixture root:

```text
/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/
```

No model artifact was downloaded to `/System/Volumes/Data`.

## Files

| role | path | bytes | sha256 |
| --- | --- | ---: | --- |
| base GGUF | `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf` | 483116416 | `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa` |
| GGUF LoRA | `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf` | 9023744 | `687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc` |

Total downloaded model bytes: 492140160, under the 2 GiB per-round cap.

## Verification

```sh
cd /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0
shasum -a 256 -c SHA256SUMS
python3 flux/tests/validate_real_llama_fixture_pair.py
```

Validation result on 2026-07-08: both GGUF files matched the expected size and
SHA-256 hash, the fixture root was outside the system disk, and the inventory
scanner reported one base GGUF plus one GGUF LoRA under the fixture root.

## Next

Run 8.4 Real LoRA Attach Smoke with:

```sh
llama-cli \
  -m /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf \
  --lora /Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf \
  -p "Say ok." -n 8 --no-warmup --mmap
```
