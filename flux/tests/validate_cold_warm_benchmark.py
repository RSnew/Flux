#!/usr/bin/env python3
"""Validate cold-vs-warm adapter benchmark behavior."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
BENCHMARK = ROOT / "flux" / "tests" / "adapter_cold_warm_benchmark.py"
PROMPT = "Explain safe password hashing."
BACKEND = "mock-adapter-runtime"


def assert_cold_warm_records(records: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> None:
    if len(records) != 2:
        raise AssertionError(f"expected two benchmark records, got {len(records)}")

    cold, warm = records
    for record in records:
        adpt_v1.validate_benchmark_v1_record(record)
        if record["adapter"] != "security_stable_v1":
            raise AssertionError(f"unexpected adapter id: {record}")
        if record["backend"] != BACKEND:
            raise AssertionError(f"unexpected backend: {record}")
        if record["prompt_hash"] != adpt_v1.prompt_sha256(PROMPT):
            raise AssertionError(f"unexpected prompt hash: {record}")
        if record["cache_items"] != 1:
            raise AssertionError(f"expected one cached adapter: {record}")
        if record["mapped_mib"] != record["size_mib"]:
            raise AssertionError(f"single-adapter mapped size mismatch: {record}")

    if cold["cache_hit"] is not False:
        raise AssertionError(f"cold run should be a cache miss: {cold}")
    if warm["cache_hit"] is not True:
        raise AssertionError(f"warm run should be a cache hit: {warm}")
    if cold["mmap_ms"] != cold["load_ms"]:
        raise AssertionError(f"cold mmap_ms should account for lookup time: {cold}")
    if warm["mmap_ms"] != 0.0:
        raise AssertionError(f"warm mmap_ms should be zero because mmap is reused: {warm}")
    expected_prefetch_bytes = adpt_v1.parse_adpt(SECURITY).header.tensor_data_len
    if cold["prefetch_bytes"] != expected_prefetch_bytes:
        raise AssertionError(f"cold run should prefetch the tensor payload bytes: {cold}")
    if cold["prefetch_ms"] < 0:
        raise AssertionError(f"cold run prefetch_ms should be non-negative: {cold}")
    if warm["prefetch_bytes"] != 0:
        raise AssertionError(f"warm cache hit should not issue prefetch again: {warm}")
    if warm["prefetch_ms"] != 0.0:
        raise AssertionError(f"warm cache hit should report zero prefetch_ms: {warm}")
    if cold["domain"] != warm["domain"] or cold["base_model_id"] != warm["base_model_id"]:
        raise AssertionError(f"cold/warm adapter identity changed: {records}")


def validate_direct_benchmark() -> None:
    records = adpt_v1.run_cold_warm_adapter_benchmark(
        SECURITY,
        prompt=PROMPT,
        backend=BACKEND,
    )
    assert_cold_warm_records(records)
    parsed = json.loads(adpt_v1.benchmark_v1_records_json(records))
    assert_cold_warm_records(parsed)


def validate_cli_benchmark() -> None:
    output = subprocess.check_output(
        [
            sys.executable,
            str(BENCHMARK),
            str(SECURITY),
            "--prompt",
            PROMPT,
            "--backend",
            BACKEND,
        ],
        text=True,
    )
    assert_cold_warm_records(json.loads(output))


def validate_errors() -> None:
    try:
        adpt_v1.run_cold_warm_adapter_benchmark(SECURITY, prompt="", backend=BACKEND)
    except ValueError as exc:
        if "prompt must be a non-empty string" not in str(exc):
            raise AssertionError(f"unexpected empty prompt error: {exc}") from exc
    else:
        raise AssertionError("empty prompt should fail")

    try:
        adpt_v1.run_cold_warm_adapter_benchmark(
            SECURITY,
            prompt=PROMPT,
            backend=BACKEND,
            max_memory_bytes=1,
        )
    except adpt_v1.ADPTParseError as exc:
        if "exceeds cache max_memory_bytes" not in str(exc):
            raise AssertionError(f"unexpected memory budget error: {exc}") from exc
    else:
        raise AssertionError("undersized cache budget should fail")


def main() -> int:
    validate_direct_benchmark()
    validate_cli_benchmark()
    validate_errors()
    print("cold/warm adapter benchmark validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        adpt_v1.ADPTParseError,
    ) as exc:
        print(f"cold/warm adapter benchmark validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
