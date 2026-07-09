#!/usr/bin/env python3
"""Validate KV cache integration design and benchmark fields."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-kv-cache.md"
SCHEMA = ROOT / "docs" / "adapter-benchmark-v1.schema.json"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
PROMPT = "Explain safe password hashing."


REQUIRED_DOC_SNIPPETS = (
    "separate but telemetry-linked",
    "Adapter cache responsibilities",
    "KV cache responsibilities",
    "kv_cache_bytes",
    "kv_reuse_hit",
    "kv_reuse_tokens",
    "Do not add KV bytes to `mapped_mib`",
    "PagedAttention",
    "SGLang",
    "FASTLIBRA",
    "Do not implement a KV allocator in task 7.4",
)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    missing = [snippet for snippet in REQUIRED_DOC_SNIPPETS if snippet not in text]
    if missing:
        raise AssertionError(f"KV cache design missing snippets: {missing}")


def validate_schema_fields() -> None:
    schema = load_json(SCHEMA)
    required = schema.get("required", [])
    properties = schema.get("properties", {})
    for field in ("kv_cache_bytes", "kv_reuse_hit", "kv_reuse_tokens"):
        if field not in required:
            raise AssertionError(f"benchmark schema missing required KV field: {field}")
        if field not in properties:
            raise AssertionError(f"benchmark schema missing KV property: {field}")
    if properties["kv_cache_bytes"].get("type") != "integer":
        raise AssertionError("kv_cache_bytes must be an integer field")
    if properties["kv_reuse_hit"].get("type") != "boolean":
        raise AssertionError("kv_reuse_hit must be a boolean field")
    if properties["kv_reuse_tokens"].get("type") != "integer":
        raise AssertionError("kv_reuse_tokens must be an integer field")


def deterministic_lookup() -> tuple[adpt_v1.MMapAdapter, adpt_v1.AdapterCacheLookup]:
    adapter = adpt_v1.MMapAdapter.open(SECURITY)
    stats = adpt_v1.AdapterCacheStats(
        max_items=2,
        max_memory_bytes=4096,
        cache_items=1,
        mapped_bytes=adapter.mapped_size,
        logical_adapter_bytes=adapter.logical_adapter_bytes,
        estimated_resident_bytes=adapter.estimated_resident_bytes,
        rss_bytes=64 * adpt_v1.MIB,
        hits=0,
        misses=1,
        evictions=0,
    )
    return adapter, adpt_v1.AdapterCacheLookup(
        adapter=adapter,
        cache_hit=False,
        stats=stats,
    )


def validate_default_benchmark_kv_values() -> None:
    records = adpt_v1.run_cold_warm_adapter_benchmark(SECURITY, prompt=PROMPT)
    if len(records) != 2:
        raise AssertionError(f"cold/warm benchmark should emit two records: {records}")
    for record in records:
        adpt_v1.validate_benchmark_v1_record(record)
        if record["kv_cache_bytes"] != 0:
            raise AssertionError(f"default kv_cache_bytes should be zero: {record}")
        if record["kv_reuse_hit"] is not False:
            raise AssertionError(f"default kv_reuse_hit should be false: {record}")
        if record["kv_reuse_tokens"] != 0:
            raise AssertionError(f"default kv_reuse_tokens should be zero: {record}")


def validate_explicit_kv_reuse_record() -> None:
    adapter, lookup = deterministic_lookup()
    try:
        record = adpt_v1.adapter_benchmark_v1_record(
            lookup,
            prompt=PROMPT,
            backend="mock-adapter-runtime",
            load_ms=2.0,
            mmap_ms=0.5,
            attach_ms=0.25,
            first_token_ms=3.5,
            generate_ms=4.0,
            detach_ms=0.1,
            ok=True,
            kv_cache_bytes=786432,
            kv_reuse_hit=True,
            kv_reuse_tokens=192,
        )
    finally:
        adapter.close()

    adpt_v1.validate_benchmark_v1_record(record)
    expected = {
        "kv_cache_bytes": 786432,
        "kv_reuse_hit": True,
        "kv_reuse_tokens": 192,
    }
    actual = {field: record[field] for field in expected}
    if actual != expected:
        raise AssertionError(f"explicit KV reuse fields changed: {actual}")


def validate_bad_kv_records() -> None:
    adapter, lookup = deterministic_lookup()
    try:
        try:
            adpt_v1.adapter_benchmark_v1_record(
                lookup,
                prompt=PROMPT,
                backend="mock-adapter-runtime",
                load_ms=0,
                mmap_ms=0,
                attach_ms=0,
                first_token_ms=0,
                generate_ms=0,
                detach_ms=0,
                ok=True,
                kv_cache_bytes=-1,
            )
        except ValueError as exc:
            if "kv_cache_bytes must be non-negative" not in str(exc):
                raise AssertionError(f"unexpected KV bytes error: {exc}") from exc
        else:
            raise AssertionError("negative kv_cache_bytes should fail")

        try:
            adpt_v1.adapter_benchmark_v1_record(
                lookup,
                prompt=PROMPT,
                backend="mock-adapter-runtime",
                load_ms=0,
                mmap_ms=0,
                attach_ms=0,
                first_token_ms=0,
                generate_ms=0,
                detach_ms=0,
                ok=True,
                kv_reuse_hit=True,
                kv_reuse_tokens=0,
            )
        except ValueError as exc:
            if "kv_reuse_tokens must be positive" not in str(exc):
                raise AssertionError(f"unexpected KV reuse error: {exc}") from exc
        else:
            raise AssertionError("KV reuse hit with zero tokens should fail")
    finally:
        adapter.close()


def main() -> int:
    validate_doc()
    validate_schema_fields()
    validate_default_benchmark_kv_values()
    validate_explicit_kv_reuse_record()
    validate_bad_kv_records()
    print("adapter KV cache validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter KV cache validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
