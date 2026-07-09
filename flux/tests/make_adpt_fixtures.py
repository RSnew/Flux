#!/usr/bin/env python3
"""Build deterministic ADPT v1 fixture packages for runtime tests."""

from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
METADATA_DIR_NAME = "metadata"

MAGIC = b"ADPTv1\x00\x00"
VERSION = 1
HEADER_LEN = 128
CHECKSUM_OFFSET = 0x50
CHECKSUM_LEN = 32

DTYPE_CODES = {
    "f16": 1,
    "bf16": 2,
    "f32": 3,
    "q4_0": 4,
    "q5_0": 5,
    "q8_0": 6,
}

HEADER_STRUCT = struct.Struct("<8sHHIHHHHIIQQQQQQ32s16s")


@dataclass(frozen=True)
class TensorSpec:
    name: str
    shape: tuple[int, ...]
    role: str


@dataclass(frozen=True)
class FixtureSpec:
    status_dir: str
    filename: str
    metadata: dict[str, Any]
    tensors: tuple[TensorSpec, ...]

    @property
    def adapter_path(self) -> Path:
        return Path(self.status_dir) / self.filename

    @property
    def metadata_path(self) -> Path:
        return Path(METADATA_DIR_NAME) / f"{self.metadata['adapter_id']}.metadata.json"


def align(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def metadata(
    *,
    name: str,
    adapter_id: str,
    domain: str,
    base: str,
    status: str,
    version: str,
    valid_from: str,
    rank: int,
    dtype: str,
    confidence: float,
    dataset_name: str,
    dataset_rows: int,
    eval_name: str,
    eval_score: float,
    eval_threshold: float,
    supersedes: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "adapter_id": adapter_id,
        "domain": domain,
        "base": base,
        "status": status,
        "version": version,
        "valid_from": valid_from,
        "rank": rank,
        "dtype": dtype,
        "confidence": confidence,
        "supersedes": supersedes or [],
        "source_dataset": {
            "name": dataset_name,
            "uri": f"fixture://{dataset_name}",
            "sha256": sha256_hex(dataset_name),
            "rows": dataset_rows,
        },
        "eval_score": {
            "name": eval_name,
            "score": eval_score,
            "threshold": eval_threshold,
            "passed": eval_score >= eval_threshold,
        },
        "created_at": "2026-07-08T00:00:00Z",
    }


REAL_TINYLLAMA_FIXTURE_ROOT = (
    "/Volumes/RSnew_HardDisk/2T\u8bad\u7ec3ai\u8ba1\u5212/model-fixtures/"
    "tinyllama-1.1b-chat-v1.0"
)
REAL_TINYLLAMA_BASE = (
    f"{REAL_TINYLLAMA_FIXTURE_ROOT}/base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf"
)
REAL_TINYLLAMA_LORA = (
    f"{REAL_TINYLLAMA_FIXTURE_ROOT}/lora/Bob-tinyllma-law-lora-f16.gguf"
)


FIXTURES: tuple[FixtureSpec, ...] = (
    FixtureSpec(
        status_dir="stable",
        filename="security_stable_v1.adpt",
        metadata={
            "name": "Security Stable v1",
            "adapter_id": "security_stable_v1",
            "domain": "security",
            "base": "qwen2.5-1.5b",
            "status": "stable",
            "version": "v1",
            "valid_from": "2026-07-01",
            "rank": 8,
            "dtype": "f16",
            "confidence": 0.91,
            "supersedes": [],
            "source_dataset": {
                "name": "security-synthetic-smoke",
                "uri": "fixture://security-synthetic-smoke",
                "sha256": "0000000000000000000000000000000000000000000000000000000000000001",
                "rows": 4,
            },
            "eval_score": {
                "name": "security-golden-smoke",
                "score": 0.92,
                "threshold": 0.85,
                "passed": True,
            },
            "runtime_bridge": {
                "kind": "external_gguf_lora",
                "backend": "llama.cpp",
                "uri": "fixture://gguf-lora/security_stable_v1.gguf",
                "sha256": "1111111111111111111111111111111111111111111111111111111111111111",
                "payload": "gguf_lora",
            },
            "created_at": "2026-07-08T00:00:00Z",
        },
        tensors=(
            TensorSpec("lora.security.layers.0.attention.wq.a", (8, 4), "lora_a"),
            TensorSpec("lora.security.layers.0.attention.wq.b", (4, 8), "lora_b"),
        ),
    ),
    FixtureSpec(
        status_dir="candidate",
        filename="code_candidate_v1.adpt",
        metadata=metadata(
            name="Code Candidate v1",
            adapter_id="code_candidate_v1",
            domain="code",
            base="qwen2.5-1.5b",
            status="candidate",
            version="v1",
            valid_from="2026-07-08",
            rank=4,
            dtype="f16",
            confidence=0.74,
            dataset_name="code-synthetic-smoke",
            dataset_rows=6,
            eval_name="code-golden-smoke",
            eval_score=0.78,
            eval_threshold=0.8,
        ),
        tensors=(
            TensorSpec("lora.code.layers.0.mlp.gate.a", (4, 8), "lora_a"),
            TensorSpec("lora.code.layers.0.mlp.gate.b", (8, 4), "lora_b"),
        ),
    ),
    FixtureSpec(
        status_dir="candidate",
        filename="law_tinyllama_real_lora_v1.adpt",
        metadata={
            "name": "TinyLlama Law Real LoRA Reference v1",
            "adapter_id": "law_tinyllama_real_lora_v1",
            "domain": "law",
            "base": "tinyllama-1.1b-chat-v1.0.Q2_K",
            "status": "candidate",
            "version": "v1",
            "valid_from": "2026-07-08",
            "rank": 8,
            "dtype": "f16",
            "confidence": 0.5,
            "supersedes": [],
            "source_dataset": {
                "name": "tinyllama-law-real-lora-smoke",
                "uri": "fixture://tinyllama-law-real-lora-smoke",
                "sha256": "2222222222222222222222222222222222222222222222222222222222222222",
                "rows": 1,
            },
            "eval_score": {
                "name": "real-llama-lora-attach-smoke",
                "score": 1.0,
                "threshold": 1.0,
                "passed": True,
            },
            "runtime_bridge": {
                "kind": "external_gguf_lora",
                "backend": "llama.cpp",
                "uri": REAL_TINYLLAMA_LORA,
                "sha256": "687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc",
                "bytes": 9_023_744,
                "payload": "gguf_lora",
                "base_model": {
                    "model_id": "tinyllama-1.1b-chat-v1.0.Q2_K",
                    "uri": REAL_TINYLLAMA_BASE,
                    "sha256": "030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa",
                    "bytes": 483_116_416,
                    "payload": "gguf_base",
                },
            },
            "created_at": "2026-07-08T00:00:00Z",
        },
        tensors=(
            TensorSpec("lora.law.layers.0.attention.wq.a", (8, 4), "lora_a"),
            TensorSpec("lora.law.layers.0.attention.wq.b", (4, 8), "lora_b"),
        ),
    ),
    FixtureSpec(
        status_dir="archive",
        filename="flux_archive_v1.adpt",
        metadata=metadata(
            name="Flux Archive v1",
            adapter_id="flux_archive_v1",
            domain="flux",
            base="qwen2.5-1.5b",
            status="archive",
            version="v1",
            valid_from="2026-06-01",
            rank=2,
            dtype="f16",
            confidence=0.66,
            dataset_name="flux-synthetic-smoke",
            dataset_rows=5,
            eval_name="flux-golden-smoke",
            eval_score=0.71,
            eval_threshold=0.75,
        ),
        tensors=(
            TensorSpec("lora.flux.layers.0.attention.wo.a", (2, 16), "lora_a"),
            TensorSpec("lora.flux.layers.0.attention.wo.b", (16, 2), "lora_b"),
        ),
    ),
)


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def pretty_json_text(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=True) + "\n"


def deterministic_bytes(label: str, length: int) -> bytes:
    chunks: list[bytes] = []
    counter = 0
    while sum(len(chunk) for chunk in chunks) < length:
        chunks.append(hashlib.sha256(f"{label}:{counter}".encode("utf-8")).digest())
        counter += 1
    return b"".join(chunks)[:length]


def tensor_byte_len(tensor: TensorSpec, dtype: str) -> int:
    if dtype != "f16":
        raise ValueError(f"fixture builder only emits f16 tensors, got {dtype}")
    element_count = 1
    for dimension in tensor.shape:
        element_count *= dimension
    return element_count * 2


def build_tensor_index_and_data(spec: FixtureSpec) -> tuple[bytes, bytes]:
    dtype = spec.metadata["dtype"]
    tensor_data = bytearray()
    records: list[dict[str, Any]] = []

    for tensor in spec.tensors:
        data_offset = align(len(tensor_data), 64)
        tensor_data.extend(b"\x00" * (data_offset - len(tensor_data)))
        byte_len = tensor_byte_len(tensor, dtype)
        tensor_data.extend(deterministic_bytes(f"{spec.metadata['adapter_id']}:{tensor.name}", byte_len))
        records.append(
            {
                "name": tensor.name,
                "dtype": dtype,
                "shape": list(tensor.shape),
                "data_offset": data_offset,
                "byte_len": byte_len,
                "role": tensor.role,
            }
        )

    return canonical_json_bytes(records), bytes(tensor_data)


def build_adpt_bytes(spec: FixtureSpec) -> bytes:
    metadata_bytes = canonical_json_bytes(spec.metadata)
    tensor_index_bytes, tensor_data = build_tensor_index_and_data(spec)

    metadata_offset = HEADER_LEN
    tensor_index_offset = align(metadata_offset + len(metadata_bytes), 8)
    tensor_data_offset = align(tensor_index_offset + len(tensor_index_bytes), 64)

    file_size = tensor_data_offset + len(tensor_data)
    output = bytearray(file_size)
    output[metadata_offset : metadata_offset + len(metadata_bytes)] = metadata_bytes
    output[tensor_index_offset : tensor_index_offset + len(tensor_index_bytes)] = tensor_index_bytes
    output[tensor_data_offset : tensor_data_offset + len(tensor_data)] = tensor_data

    header = HEADER_STRUCT.pack(
        MAGIC,
        VERSION,
        HEADER_LEN,
        0,
        len(spec.metadata["adapter_id"].encode("utf-8")),
        len(spec.metadata["domain"].encode("utf-8")),
        len(spec.metadata["base"].encode("utf-8")),
        DTYPE_CODES[spec.metadata["dtype"]],
        spec.metadata["rank"],
        len(spec.tensors),
        len(metadata_bytes),
        len(tensor_index_bytes),
        len(tensor_data),
        metadata_offset,
        tensor_index_offset,
        tensor_data_offset,
        b"\x00" * CHECKSUM_LEN,
        b"\x00" * 16,
    )
    output[:HEADER_LEN] = header

    checksum = hashlib.sha256(output).digest()
    output[CHECKSUM_OFFSET : CHECKSUM_OFFSET + CHECKSUM_LEN] = checksum
    return bytes(output)


def write_fixtures(fixture_root: Path = DEFAULT_FIXTURE_ROOT) -> list[Path]:
    written: list[Path] = []
    fixture_root.mkdir(parents=True, exist_ok=True)
    (fixture_root / METADATA_DIR_NAME).mkdir(parents=True, exist_ok=True)

    for spec in FIXTURES:
        adapter_path = fixture_root / spec.adapter_path
        metadata_path = fixture_root / spec.metadata_path
        adapter_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.parent.mkdir(parents=True, exist_ok=True)

        adapter_path.write_bytes(build_adpt_bytes(spec))
        metadata_path.write_text(pretty_json_text(spec.metadata), encoding="utf-8")
        written.extend([adapter_path, metadata_path])

    return written


def main() -> int:
    for path in write_fixtures():
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
