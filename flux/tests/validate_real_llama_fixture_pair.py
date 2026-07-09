#!/usr/bin/env python3
"""Validate the local TinyLlama GGUF base plus GGUF LoRA smoke fixture pair."""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path

import llama_real_artifact_inventory


ROOT = Path(__file__).resolve().parents[2]
APPROVED_ROOTS = (
    Path("/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures"),
    Path("/Volumes/Mac/2T训练ai计划/model-fixtures"),
)
FIXTURE_DIR = Path("tinyllama-1.1b-chat-v1.0")
HASH_CHUNK_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class ExpectedFile:
    relative_path: Path
    size_bytes: int
    sha256: str


EXPECTED_FILES = (
    ExpectedFile(
        Path("base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf"),
        483_116_416,
        "030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa",
    ),
    ExpectedFile(
        Path("lora/Bob-tinyllma-law-lora-f16.gguf"),
        9_023_744,
        "687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc",
    ),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def approved_fixture_root() -> Path:
    candidates = [root / FIXTURE_DIR for root in APPROVED_ROOTS]
    for candidate in candidates:
        if all((candidate / item.relative_path).exists() for item in EXPECTED_FILES):
            return candidate
    formatted = ", ".join(str(candidate) for candidate in candidates)
    raise AssertionError(f"real llama fixture pair not found under approved roots: {formatted}")


def validate_not_system_disk(path: Path) -> None:
    resolved = path.resolve()
    if str(resolved).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"fixture is on system data volume: {resolved}")
    if not any(str(resolved).startswith(str(root.resolve()) + "/") for root in APPROVED_ROOTS if root.exists()):
        raise AssertionError(f"fixture is outside approved model-fixtures roots: {resolved}")


def expected_sha256s_text() -> str:
    lines = [f"{item.sha256}  {item.relative_path.as_posix()}" for item in EXPECTED_FILES]
    return "\n".join(lines) + "\n"


def validate_sha256s_file(root: Path) -> None:
    path = root / "SHA256SUMS"
    if not path.exists():
        raise AssertionError(f"missing SHA256SUMS: {path}")
    if path.read_text(encoding="utf-8") != expected_sha256s_text():
        raise AssertionError(f"SHA256SUMS content drifted: {path}")


def validate_files(root: Path) -> None:
    validate_not_system_disk(root)
    validate_sha256s_file(root)
    for expected in EXPECTED_FILES:
        path = root / expected.relative_path
        validate_not_system_disk(path)
        size = path.stat().st_size
        if size != expected.size_bytes:
            raise AssertionError(f"{path} size {size} != expected {expected.size_bytes}")
        digest = sha256_file(path)
        if digest != expected.sha256:
            raise AssertionError(f"{path} sha256 {digest} != expected {expected.sha256}")


def validate_inventory_sees_pair(root: Path) -> None:
    records, _ = llama_real_artifact_inventory.scan_roots([root])
    summary = llama_real_artifact_inventory.summary(records, [str(root)])
    if summary["base_gguf_count"] != 1:
        raise AssertionError(f"expected one base GGUF in fixture root: {summary}")
    if summary["lora_gguf_count"] != 1:
        raise AssertionError(f"expected one GGUF LoRA in fixture root: {summary}")
    if not summary["compatible_local_gguf_pair_found"]:
        raise AssertionError(f"inventory did not report a compatible local pair: {summary}")
    if summary["false_positive_build_cache_matches"] != 0:
        raise AssertionError(f"inventory reported build/cache false positives: {summary}")


def main() -> int:
    root = approved_fixture_root()
    validate_files(root)
    validate_inventory_sees_pair(root)
    print(f"real llama fixture pair validation ok: {root}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError) as exc:
        print(f"real llama fixture pair validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
