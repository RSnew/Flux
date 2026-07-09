# Real llama.cpp Fixture Acquisition

Task id: 8.2 Tiny Fixture Acquisition Plan.

No download was performed in this round.

## Decision

The local inventory did not find a compatible base GGUF plus GGUF LoRA pair, so
the next fixture acquisition should download one tiny TinyLlama base GGUF and
one matching GGUF LoRA adapter to an external/project fixture directory.

Preferred target root:

- `/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures`
- fallback: `/Volumes/Mac/2T训练ai计划/model-fixtures`

Suggested layout:

```text
model-fixtures/
  tinyllama-1.1b-chat-v1.0/
    base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf
    lora/Bob-tinyllma-law-lora-f16.gguf
    SHA256SUMS
```

## Planned Files

| role | repo | file | expected bytes | sha256 | license note |
| --- | --- | --- | ---: | --- | --- |
| base GGUF | `TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF` | `tinyllama-1.1b-chat-v1.0.Q2_K.gguf` | 483116416 | `030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa` | repo card reports `apache-2.0`; original TinyLlama Chat base is the model family used by the LoRA tree |
| LoRA GGUF | `juanvic/Bob-tinyllma-law-lora-F16-GGUF` | `Bob-tinyllma-law-lora-f16.gguf` | 9023744 | `687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc` | model card does not publish a license field; use only as a smoke-test fixture unless license is clarified |

Total planned download bytes: 492140160, under 2 GiB.

## Verification Plan

1. Download only the two named files into the selected `model-fixtures` path.
2. Write a `SHA256SUMS` file containing the expected hashes above.
3. Run:

```sh
cd /Volumes/Mac/2T训练ai计划/model-fixtures/tinyllama-1.1b-chat-v1.0
shasum -a 256 -c SHA256SUMS
llama-cli -m base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf --lora lora/Bob-tinyllma-law-lora-f16.gguf -p "Say ok." -n 8 --no-warmup
```

Use the `/Volumes/RSnew_HardDisk/...` root instead if that volume is available
and preferred at acquisition time.

## Sources Checked

- Hugging Face model card/API: `https://huggingface.co/TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF`
- Hugging Face model card/API: `https://huggingface.co/juanvic/Bob-tinyllma-law-lora-F16-GGUF`
