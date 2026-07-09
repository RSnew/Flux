# ADPT v1 Adapter Package

ADPT v1 is the canonical on-disk package for disk-resident adapters,
experts, and small model deltas. The runtime must be able to inspect and mmap
an ADPT file without loading the full tensor payload into resident memory.

The format has three goals:

- make metadata and tensor ranges discoverable from a fixed-size header;
- keep tensor bytes mmap-friendly through explicit offsets and alignment;
- make corruption and incompatible packages fail before runtime attach.

## File Layout

All integer fields are little-endian. Offsets are absolute byte offsets from the
start of the file.

```text
+----------------------+ 0
| fixed header         | header_len bytes, 128 for v1
+----------------------+ metadata_offset, 64-byte aligned
| metadata JSON        | metadata_len bytes
+----------------------+ tensor_index_offset, 8-byte aligned
| tensor index JSON    | tensor_index_len bytes
+----------------------+ tensor_data_offset, 64-byte aligned
| tensor data bytes    | tensor_data_len bytes
+----------------------+ end of file
```

Padding between sections MUST be zero-filled. v1 has no trailer; the file size
MUST equal `tensor_data_offset + tensor_data_len`.

## Fixed Header

The fixed header is 128 bytes. A parser MUST reject files shorter than
`header_len`, files whose `header_len` is not 128 for version 1, and files whose
section ranges overflow or point outside the file.

| Offset | Size | Field | Type | Rule |
| --- | ---: | --- | --- | --- |
| `0x00` | 8 | `magic` | bytes | MUST be `41 44 50 54 76 31 00 00` (`ADPTv1\0\0`) |
| `0x08` | 2 | `version` | `u16` | MUST be `1` |
| `0x0a` | 2 | `header_len` | `u16` | MUST be `128` |
| `0x0c` | 4 | `flags` | `u32` | MUST be `0` unless every set bit is supported |
| `0x10` | 2 | `adapter_id_len` | `u16` | UTF-8 byte length of `metadata.adapter_id` |
| `0x12` | 2 | `domain_len` | `u16` | UTF-8 byte length of `metadata.domain` |
| `0x14` | 2 | `base_model_id_len` | `u16` | UTF-8 byte length of `metadata.base` |
| `0x16` | 2 | `dtype` | `u16` | Canonical package dtype code |
| `0x18` | 4 | `rank` | `u32` | Adapter rank; `0` only for non-LoRA experts |
| `0x1c` | 4 | `tensor_count` | `u32` | Number of tensor index records |
| `0x20` | 8 | `metadata_len` | `u64` | Metadata JSON byte length, non-zero |
| `0x28` | 8 | `tensor_index_len` | `u64` | Tensor index JSON byte length, non-zero |
| `0x30` | 8 | `tensor_data_len` | `u64` | Tensor payload byte length |
| `0x38` | 8 | `metadata_offset` | `u64` | MUST equal `header_len` in v1 |
| `0x40` | 8 | `tensor_index_offset` | `u64` | MUST equal `align8(metadata_offset + metadata_len)` |
| `0x48` | 8 | `tensor_data_offset` | `u64` | MUST equal `align64(tensor_index_offset + tensor_index_len)` |
| `0x50` | 32 | `checksum` | bytes | SHA-256 of the full file with this field zeroed |
| `0x70` | 16 | `reserved` | bytes | MUST be all zero |

### DType Codes

| Code | DType |
| ---: | --- |
| `1` | `f16` |
| `2` | `bf16` |
| `3` | `f32` |
| `4` | `q4_0` |
| `5` | `q5_0` |
| `6` | `q8_0` |

The header `dtype` MUST match `metadata.dtype`. Mixed dtype packages are not
valid in v1; they need a future version or a feature flag.

### Checksum

To write the checksum:

1. Build the full file with bytes `0x50..0x6f` set to zero.
2. Compute SHA-256 over every byte of the file.
3. Write the 32-byte digest into `checksum`.

To verify the checksum, a parser MUST copy or stream the file while treating
bytes `0x50..0x6f` as zero, then compare the digest to the header value. The
checksum covers header fields, padding, metadata, tensor index, and tensor data.

## Metadata JSON

Metadata is UTF-8 JSON object data. v1 metadata MUST conform to
`docs/adpt-v1-metadata.schema.json`.

Required fields:

- `name`
- `adapter_id`
- `domain`
- `base`
- `status`
- `version`
- `valid_from`
- `rank`
- `dtype`
- `confidence`
- `supersedes`
- `source_dataset`
- `eval_score`
- `created_at`

`base` is the canonical metadata key for the base model id. Runtime APIs may
display it as `base_model_id`, but the package metadata uses `base` to remain
compatible with existing registry records.

Status values are:

- `stable`
- `candidate`
- `archive`
- `deprecated`

The header and metadata MUST agree on `adapter_id_len`, `domain_len`,
`base_model_id_len`, `rank`, and `dtype`. A registry MAY copy metadata fields
into its index, but the ADPT package remains the source of truth.

### Optional Runtime Bridge

ADPT v1 metadata MAY include `runtime_bridge` when a runtime can attach an
external backend-native adapter without converting the ADPT tensor section.
The v0 bridge kind is `external_gguf_lora`:

```json
{
  "kind": "external_gguf_lora",
  "backend": "llama.cpp",
  "uri": "fixture://gguf-lora/security_stable_v1.gguf",
  "sha256": "1111111111111111111111111111111111111111111111111111111111111111",
  "payload": "gguf_lora"
}
```

This bridge does not embed GGUF LoRA bytes in the ADPT file. ADPT remains the
registry, routing, mmap, checksum, and telemetry package; the backend-native
GGUF LoRA payload is referenced by URI and must be verified by SHA-256 before a
real llama.cpp backend attaches it.

When an ADPT fixture references a real local llama.cpp artifact pair, the
bridge MAY also include the LoRA byte size and a `base_model` object:

```json
{
  "kind": "external_gguf_lora",
  "backend": "llama.cpp",
  "uri": "/Volumes/RSnew_HardDisk/2T\\u8bad\\u7ec3ai\\u8ba1\\u5212/model-fixtures/tinyllama-1.1b-chat-v1.0/lora/Bob-tinyllma-law-lora-f16.gguf",
  "sha256": "687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc",
  "bytes": 9023744,
  "payload": "gguf_lora",
  "base_model": {
    "model_id": "tinyllama-1.1b-chat-v1.0.Q2_K",
    "uri": "/Volumes/RSnew_HardDisk/2T\\u8bad\\u7ec3ai\\u8ba1\\u5212/model-fixtures/tinyllama-1.1b-chat-v1.0/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf",
    "sha256": "030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa",
    "bytes": 483116416,
    "payload": "gguf_base"
  }
}
```

The runtime contract must reject local attach if the ADPT `base`, bridge
`base_model.model_id`, open model path, byte sizes, or hashes do not match.

### Optional Prefetch Hints

ADPT v1 metadata MAY include `prefetch` to tell the mmap cache which tensor
payload windows should receive best-effort read-ahead on a cold adapter miss.
The v0 hint format is:

```json
{
  "ranges": [
    {
      "label": "all_tensor_data",
      "section": "tensor_data",
      "offset": 0,
      "length": 131072
    }
  ]
}
```

`offset` and `length` are byte ranges relative to `tensor_data_offset`, not
absolute file offsets. Parsers MUST reject negative offsets, non-positive
lengths, unsupported sections, overlapping ranges, and ranges outside
`tensor_data_len`. When `prefetch` is absent, runtimes SHOULD derive default
prefetch ranges from the tensor index by merging contiguous tensor payload
ranges. Prefetch is advisory: failing OS read-ahead MUST NOT make an otherwise
valid adapter fail to open, but benchmark records MUST report requested
`prefetch_bytes` and elapsed `prefetch_ms`.

## Tensor Index JSON

The tensor index is UTF-8 JSON array data. Each element describes one range in
the tensor data section:

```json
{
  "name": "lora.layers.0.attention.wq.a",
  "dtype": "f16",
  "shape": [8, 4096],
  "data_offset": 0,
  "byte_len": 65536,
  "role": "lora_a"
}
```

Required tensor fields:

- `name`: non-empty string, unique within the package.
- `dtype`: one of the dtype strings listed above and equal to the package dtype.
- `shape`: non-empty array of positive integers.
- `data_offset`: byte offset relative to `tensor_data_offset`.
- `byte_len`: number of bytes in this tensor.

For every tensor, `data_offset + byte_len` MUST be less than or equal to
`tensor_data_len`. Tensor ranges MUST NOT overlap. v1 writers SHOULD sort
records by runtime access order, then by tensor name for deterministic fixtures.

## Alignment Rules

- `header_len` MUST be a multiple of 64.
- `metadata_offset` MUST be 64-byte aligned and equal to `header_len`.
- `tensor_index_offset` MUST be 8-byte aligned.
- `tensor_data_offset` MUST be 64-byte aligned.
- Tensor `data_offset` SHOULD be 64-byte aligned when padding cost is
  acceptable; parsers only require section range validity.
- All section padding bytes MUST be zero.

## Legacy Prototype Note

Older local `adapter-runtime` fixtures use a 64-byte `ADPT` prototype header
with 32-bit offsets and FNV-1a checksum. That prototype is useful for historical
bridge smoke tests, but it is not canonical ADPT v1. A future parser may expose
a separate `legacy_adpt64` compatibility mode; the strict ADPT v1 parser MUST
require the header defined above.
