#!/usr/bin/env python3
"""Validate mmap/cache memory accounting fields for benchmark JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
CODE = FIXTURE_ROOT / "candidate" / "code_candidate_v1.adpt"
FLUX = FIXTURE_ROOT / "archive" / "flux_archive_v1.adpt"
FIXTURES = (SECURITY, CODE, FLUX)

REQUIRED_BENCHMARK_FIELDS = {
    "adapter_id",
    "cache_hit",
    "cache_items",
    "domain",
    "estimated_resident_bytes",
    "estimated_resident_mib",
    "logical_adapter_bytes",
    "logical_adapter_mib",
    "mapped_bytes",
    "mapped_mib",
    "rss_bytes",
    "rss_mib",
    "size_mib",
    "status",
}


def fixture_budget() -> int:
    return sum(path.stat().st_size for path in FIXTURES)


def expected_logical_bytes(paths: tuple[Path, ...]) -> int:
    return sum(adpt_v1.parse_adpt(path).header.tensor_data_len for path in paths)


def expected_estimated_resident_bytes(paths: tuple[Path, ...]) -> int:
    total = 0
    for path in paths:
        package = adpt_v1.parse_adpt(path)
        total += adpt_v1.estimate_adapter_resident_bytes(package.header, package.file_size)
    return total


def assert_benchmark_fields(fields: dict[str, object], *, cache_hit: bool) -> None:
    missing = REQUIRED_BENCHMARK_FIELDS - set(fields)
    if missing:
        raise AssertionError(f"benchmark fields missing: {sorted(missing)}")
    if fields["cache_hit"] is not cache_hit:
        raise AssertionError(f"unexpected cache_hit field: {fields}")
    if fields["cache_items"] < 1:
        raise AssertionError(f"cache_items should be positive while cached: {fields}")
    if fields["mapped_mib"] <= 0:
        raise AssertionError(f"mapped_mib should be positive while cached: {fields}")
    if fields["rss_mib"] < 0:
        raise AssertionError(f"rss_mib should be non-negative: {fields}")
    json.dumps(fields, sort_keys=True)


def validate_adapter_level_estimates() -> None:
    with adpt_v1.MMapAdapter.open(SECURITY) as adapter:
        if adapter.logical_adapter_bytes != adapter.package.header.tensor_data_len:
            raise AssertionError("logical_adapter_bytes must match tensor_data_len")
        if adapter.estimated_resident_bytes <= 0:
            raise AssertionError("estimated resident bytes should be positive")
        if adapter.estimated_resident_bytes > adapter.mapped_size:
            raise AssertionError("resident estimate should not exceed mapped bytes")


def validate_cache_hit_miss_benchmark_fields() -> None:
    with adpt_v1.AdapterCache(max_items=3, max_memory_bytes=fixture_budget()) as cache:
        miss = cache.get_with_accounting(SECURITY)
        assert_benchmark_fields(miss.to_benchmark_fields(), cache_hit=False)

        hit = cache.get_with_accounting(SECURITY)
        assert_benchmark_fields(hit.to_benchmark_fields(), cache_hit=True)
        if miss.adapter is not hit.adapter:
            raise AssertionError("cache hit should reuse the mmap adapter")
        if hit.stats.hits != 1 or hit.stats.misses != 1:
            raise AssertionError(f"unexpected cache hit/miss stats: {hit.stats}")


def validate_cache_memory_totals() -> None:
    cache = adpt_v1.AdapterCache(max_items=3, max_memory_bytes=fixture_budget())
    try:
        lookup = None
        for path in FIXTURES:
            lookup = cache.get_with_accounting(path)
        if lookup is None:
            raise AssertionError("expected at least one fixture lookup")

        stats = lookup.stats
        expected_mapped = fixture_budget()
        expected_logical = expected_logical_bytes(FIXTURES)
        expected_resident = expected_estimated_resident_bytes(FIXTURES)
        if stats.mapped_bytes != expected_mapped:
            raise AssertionError(f"mapped byte total mismatch: {stats}")
        if stats.logical_adapter_bytes != expected_logical:
            raise AssertionError(f"logical byte total mismatch: {stats}")
        if stats.estimated_resident_bytes != expected_resident:
            raise AssertionError(f"resident estimate mismatch: {stats}")
        if stats.mapped_mib != adpt_v1.bytes_to_mib(expected_mapped):
            raise AssertionError(f"mapped_mib mismatch: {stats}")
        if stats.rss_bytes < 0:
            raise AssertionError(f"rss_bytes should be non-negative: {stats}")

        fields = lookup.to_benchmark_fields()
        assert_benchmark_fields(fields, cache_hit=False)
        if fields["mapped_bytes"] != expected_mapped:
            raise AssertionError(f"benchmark mapped_bytes mismatch: {fields}")
    finally:
        cache.close()

    stats_after_close = cache.stats()
    if stats_after_close.mapped_bytes != 0:
        raise AssertionError(f"cache close should clear mapped bytes: {stats_after_close}")
    if stats_after_close.logical_adapter_bytes != 0:
        raise AssertionError(f"cache close should clear logical bytes: {stats_after_close}")
    if stats_after_close.estimated_resident_bytes != 0:
        raise AssertionError(f"cache close should clear resident estimate: {stats_after_close}")


def main() -> int:
    validate_adapter_level_estimates()
    validate_cache_hit_miss_benchmark_fields()
    validate_cache_memory_totals()
    print("memory accounting validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"memory accounting validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
