#!/usr/bin/env python3
"""Validate ADPT prefetch hints, cache prefetch calls, and benchmark fields."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import make_adpt_fixtures


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
METADATA_SCHEMA = ROOT / "docs" / "adpt-v1-metadata.schema.json"
BENCHMARK_SCHEMA = ROOT / "docs" / "adapter-benchmark-v1.schema.json"
ADPT_SPEC = ROOT / "docs" / "adpt-v1.md"
PROMPT = "Explain safe password hashing."


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def explicit_prefetch_spec(*, bad_length: bool = False) -> make_adpt_fixtures.FixtureSpec:
    metadata = make_adpt_fixtures.metadata(
        name="Prefetch Security v1",
        adapter_id="prefetch_security_v1",
        domain="security",
        base="qwen2.5-1.5b",
        status="stable",
        version="v1",
        valid_from="2026-07-08",
        rank=8,
        dtype="f16",
        confidence=0.50,
        dataset_name="prefetch-security-smoke",
        dataset_rows=2,
        eval_name="prefetch-security-golden",
        eval_score=0.90,
        eval_threshold=0.80,
    )
    metadata["prefetch"] = {
        "ranges": [
            {
                "label": "second_tensor_only",
                "section": "tensor_data",
                "offset": 64,
                "length": 4096 if bad_length else 64,
            }
        ]
    }
    return make_adpt_fixtures.FixtureSpec(
        status_dir="stable",
        filename="prefetch_security_v1.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec(
                "lora.security.layers.0.attention.wq.a",
                (8, 4),
                "lora_a",
            ),
            make_adpt_fixtures.TensorSpec(
                "lora.security.layers.0.attention.wq.b",
                (4, 8),
                "lora_b",
            ),
        ),
    )


def validate_default_prefetch_ranges() -> None:
    package = adpt_v1.parse_adpt(SECURITY)
    ranges = package.prefetch_ranges
    if len(ranges) != 1:
        raise AssertionError(f"security fixture should have one derived prefetch range: {ranges}")
    only = ranges[0]
    expected = {
        "file_offset": package.header.tensor_data_offset,
        "label": "tensor_data:0",
        "length": package.header.tensor_data_len,
        "offset": 0,
        "section": "tensor_data",
    }
    if only.to_json() != expected:
        raise AssertionError(f"unexpected derived prefetch range: {only.to_json()}")


def validate_explicit_metadata_prefetch() -> None:
    with tempfile.TemporaryDirectory(prefix="adpt-prefetch-") as temp_dir:
        adapter_path = Path(temp_dir) / "prefetch_security_v1.adpt"
        adapter_path.write_bytes(make_adpt_fixtures.build_adpt_bytes(explicit_prefetch_spec()))
        package = adpt_v1.parse_adpt(adapter_path)

    ranges = package.prefetch_ranges
    if len(ranges) != 1:
        raise AssertionError(f"explicit prefetch should produce one range: {ranges}")
    expected = {
        "file_offset": package.header.tensor_data_offset + 64,
        "label": "second_tensor_only",
        "length": 64,
        "offset": 64,
        "section": "tensor_data",
    }
    if ranges[0].to_json() != expected:
        raise AssertionError(f"explicit prefetch range mismatch: {ranges[0].to_json()}")


def validate_bad_prefetch_rejected() -> None:
    with tempfile.TemporaryDirectory(prefix="adpt-prefetch-bad-") as temp_dir:
        adapter_path = Path(temp_dir) / "bad_prefetch_security_v1.adpt"
        adapter_path.write_bytes(
            make_adpt_fixtures.build_adpt_bytes(explicit_prefetch_spec(bad_length=True))
        )
        try:
            adpt_v1.parse_adpt(adapter_path)
        except adpt_v1.ADPTParseError as exc:
            if "metadata.prefetch invalid" not in str(exc):
                raise AssertionError(f"unexpected bad prefetch error: {exc}") from exc
        else:
            raise AssertionError("out-of-range prefetch hint should fail")


def validate_cache_prefetch_accounting() -> None:
    expected_bytes = adpt_v1.parse_adpt(SECURITY).header.tensor_data_len
    with adpt_v1.MMapAdapter.open(SECURITY) as adapter:
        result = adapter.prefetch()
        if result.bytes != expected_bytes or result.range_count != 1:
            raise AssertionError(f"direct adapter prefetch result mismatch: {result}")
        if result.elapsed_ms < 0:
            raise AssertionError(f"direct adapter prefetch_ms must be non-negative: {result}")

    with adpt_v1.AdapterCache(
        max_items=1,
        max_memory_bytes=SECURITY.stat().st_size,
    ) as cache:
        cold = cache.get_with_accounting(SECURITY)
        warm = cache.get_with_accounting(SECURITY)
        if cold.cache_hit is not False or warm.cache_hit is not True:
            raise AssertionError(f"unexpected cache hit states: cold={cold} warm={warm}")
        if cold.prefetch_result.bytes != expected_bytes:
            raise AssertionError(f"cold miss should prefetch tensor bytes: {cold.prefetch_result}")
        if cold.prefetch_result.elapsed_ms < 0:
            raise AssertionError(f"cold prefetch_ms must be non-negative: {cold.prefetch_result}")
        if warm.prefetch_result.bytes != 0 or warm.prefetch_result.elapsed_ms != 0.0:
            raise AssertionError(f"warm hit should not prefetch again: {warm.prefetch_result}")


def validate_benchmark_prefetch_fields() -> None:
    expected_bytes = adpt_v1.parse_adpt(SECURITY).header.tensor_data_len
    records = adpt_v1.run_cold_warm_adapter_benchmark(SECURITY, prompt=PROMPT)
    cold, warm = records
    for record in records:
        adpt_v1.validate_benchmark_v1_record(record)
        if "prefetch_bytes" not in record or "prefetch_ms" not in record:
            raise AssertionError(f"benchmark record missing prefetch fields: {record}")
    if cold["prefetch_bytes"] != expected_bytes:
        raise AssertionError(f"cold benchmark prefetch_bytes mismatch: {cold}")
    if warm["prefetch_bytes"] != 0 or warm["prefetch_ms"] != 0.0:
        raise AssertionError(f"warm benchmark should report zero prefetch: {warm}")


def validate_schema_and_doc() -> None:
    metadata_schema = load_json(METADATA_SCHEMA)
    if "prefetch" not in metadata_schema.get("properties", {}):
        raise AssertionError("metadata schema missing prefetch property")
    benchmark_schema = load_json(BENCHMARK_SCHEMA)
    for field in ("prefetch_bytes", "prefetch_ms"):
        if field not in benchmark_schema.get("required", []):
            raise AssertionError(f"benchmark schema missing required field: {field}")
        if field not in benchmark_schema.get("properties", {}):
            raise AssertionError(f"benchmark schema missing property: {field}")
    spec_text = ADPT_SPEC.read_text(encoding="utf-8")
    for phrase in (
        "Optional Prefetch Hints",
        "tensor_data_offset",
        "prefetch_bytes",
        "prefetch_ms",
    ):
        if phrase not in spec_text:
            raise AssertionError(f"ADPT spec missing prefetch phrase: {phrase}")


def main() -> int:
    validate_default_prefetch_ranges()
    validate_explicit_metadata_prefetch()
    validate_bad_prefetch_rejected()
    validate_cache_prefetch_accounting()
    validate_benchmark_prefetch_fields()
    validate_schema_and_doc()
    print("adpt prefetch hints validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        adpt_v1.ADPTParseError,
    ) as exc:
        print(f"adpt prefetch hints validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
