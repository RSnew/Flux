#!/usr/bin/env python3
"""Validate adapter benchmark JSON v1 schema and writer."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs" / "adapter-benchmark-v1.schema.json"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
EXPECTED = FIXTURE_ROOT / "expected_security_stable_v1.benchmark.json"
PROMPT = "Explain safe password hashing."


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def deterministic_lookup() -> tuple[adpt_v1.MMapAdapter, adpt_v1.AdapterCacheLookup]:
    adapter = adpt_v1.MMapAdapter.open(SECURITY)
    stats = adpt_v1.AdapterCacheStats(
        max_items=3,
        max_memory_bytes=4096,
        cache_items=1,
        mapped_bytes=adapter.mapped_size,
        logical_adapter_bytes=adapter.logical_adapter_bytes,
        estimated_resident_bytes=adapter.estimated_resident_bytes,
        rss_bytes=128 * adpt_v1.MIB,
        hits=0,
        misses=1,
        evictions=0,
    )
    prefetch_result = adpt_v1.PrefetchResult(
        bytes=adapter.package.header.tensor_data_len,
        elapsed_ms=0.125,
        range_count=1,
        method="test",
    )
    return adapter, adpt_v1.AdapterCacheLookup(
        adapter=adapter,
        cache_hit=False,
        stats=stats,
        prefetch_result=prefetch_result,
    )


def build_record() -> dict[str, Any]:
    adapter, lookup = deterministic_lookup()
    try:
        return adpt_v1.adapter_benchmark_v1_record(
            lookup,
            prompt=PROMPT,
            backend="mock-adapter-runtime",
            load_ms=1.25,
            mmap_ms=0.75,
            attach_ms=0.0,
            first_token_ms=0.0,
            generate_ms=0.0,
            detach_ms=0.0,
            ok=True,
        )
    finally:
        adapter.close()


def validate_schema() -> None:
    schema = load_json(SCHEMA_PATH)
    required = schema.get("required")
    if required != list(adpt_v1.BENCHMARK_V1_FIELDS):
        raise AssertionError(f"schema required fields mismatch: {required}")
    properties = schema.get("properties", {})
    missing_properties = set(adpt_v1.BENCHMARK_V1_FIELDS) - set(properties)
    if missing_properties:
        raise AssertionError(f"schema missing properties: {sorted(missing_properties)}")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("benchmark schema must reject additional properties")


def validate_golden_writer() -> None:
    record = build_record()
    adpt_v1.validate_benchmark_v1_record(record)
    generated = adpt_v1.benchmark_v1_json(record)
    expected = EXPECTED.read_text(encoding="utf-8")
    if generated != expected:
        raise AssertionError("benchmark writer JSON differs from golden fixture")

    with tempfile.TemporaryDirectory(prefix="adapter-benchmark-json-") as temp_dir:
        output = Path(temp_dir) / "security.benchmark.json"
        adpt_v1.write_benchmark_v1_json(record, output)
        if output.read_text(encoding="utf-8") != expected:
            raise AssertionError("write_benchmark_v1_json output differs from golden fixture")


def validate_kv_cache_fields() -> None:
    adapter, lookup = deterministic_lookup()
    try:
        record = adpt_v1.adapter_benchmark_v1_record(
            lookup,
            prompt=PROMPT,
            backend="mock-adapter-runtime",
            load_ms=1.25,
            mmap_ms=0.75,
            attach_ms=0.0,
            first_token_ms=0.0,
            generate_ms=0.0,
            detach_ms=0.0,
            ok=True,
            kv_cache_bytes=524288,
            kv_reuse_hit=True,
            kv_reuse_tokens=128,
        )
    finally:
        adapter.close()
    adpt_v1.validate_benchmark_v1_record(record)
    if record["kv_cache_bytes"] != 524288:
        raise AssertionError(f"kv_cache_bytes not preserved: {record}")
    if record["kv_reuse_hit"] is not True or record["kv_reuse_tokens"] != 128:
        raise AssertionError(f"KV reuse fields not preserved: {record}")


def validate_negative_records() -> None:
    record = build_record()
    missing = dict(record)
    missing.pop("adapter")
    try:
        adpt_v1.validate_benchmark_v1_record(missing)
    except ValueError as exc:
        if "missing field: adapter" not in str(exc):
            raise AssertionError(f"unexpected missing-field error: {exc}") from exc
    else:
        raise AssertionError("missing adapter field should fail")

    extra = dict(record)
    extra["schema_version"] = 1
    try:
        adpt_v1.validate_benchmark_v1_record(extra)
    except ValueError as exc:
        if "unexpected field: schema_version" not in str(exc):
            raise AssertionError(f"unexpected extra-field error: {exc}") from exc
    else:
        raise AssertionError("extra benchmark field should fail")

    adapter, lookup = deterministic_lookup()
    try:
        try:
            adpt_v1.adapter_benchmark_v1_record(
                lookup,
                prompt=PROMPT,
                backend="mock-adapter-runtime",
                load_ms=-1,
                mmap_ms=0,
                attach_ms=0,
                first_token_ms=0,
                generate_ms=0,
                detach_ms=0,
                ok=True,
            )
        except ValueError as exc:
            if "load_ms must be non-negative" not in str(exc):
                raise AssertionError(f"unexpected negative timing error: {exc}") from exc
        else:
            raise AssertionError("negative timing should fail")
    finally:
        adapter.close()

    negative_kv = dict(record)
    negative_kv["kv_cache_bytes"] = -1
    try:
        adpt_v1.validate_benchmark_v1_record(negative_kv)
    except ValueError as exc:
        if "kv_cache_bytes must be non-negative" not in str(exc):
            raise AssertionError(f"unexpected negative KV bytes error: {exc}") from exc
    else:
        raise AssertionError("negative kv_cache_bytes should fail")

    bad_reuse = dict(record)
    bad_reuse["kv_reuse_hit"] = True
    bad_reuse["kv_reuse_tokens"] = 0
    try:
        adpt_v1.validate_benchmark_v1_record(bad_reuse)
    except ValueError as exc:
        if "kv_reuse_tokens must be positive" not in str(exc):
            raise AssertionError(f"unexpected KV reuse error: {exc}") from exc
    else:
        raise AssertionError("KV reuse hit without tokens should fail")


def main() -> int:
    validate_schema()
    validate_golden_writer()
    validate_kv_cache_fields()
    validate_negative_records()
    print("adapter benchmark JSON v1 validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter benchmark JSON validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
