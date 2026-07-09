#!/usr/bin/env python3
"""Validate AdapterCache v0 LRU behavior and accounting."""

from __future__ import annotations

import sys
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
CODE = FIXTURE_ROOT / "candidate" / "code_candidate_v1.adpt"
FLUX = FIXTURE_ROOT / "archive" / "flux_archive_v1.adpt"
FIXTURES = (SECURITY, CODE, FLUX)


def total_fixture_bytes(*paths: Path) -> int:
    return sum(path.stat().st_size for path in paths)


def validate_cache_config_errors() -> None:
    for kwargs, expected in (
        ({"max_items": 0, "max_memory_bytes": 1024}, "max_items"),
        ({"max_items": 1, "max_memory_bytes": 0}, "max_memory_bytes"),
    ):
        try:
            adpt_v1.AdapterCache(**kwargs)
        except ValueError as exc:
            if expected not in str(exc):
                raise AssertionError(f"unexpected config error: {exc}") from exc
        else:
            raise AssertionError(f"expected config error for {kwargs}")


def validate_hit_miss_accounting() -> None:
    with adpt_v1.AdapterCache(
        max_items=2,
        max_memory_bytes=total_fixture_bytes(*FIXTURES),
    ) as cache:
        first = cache.get(SECURITY)
        second = cache.get(SECURITY)
        if first is not second:
            raise AssertionError("cache hit should reuse the live MMapAdapter")

        stats = cache.stats()
        if stats.hits != 1 or stats.misses != 1 or stats.evictions != 0:
            raise AssertionError(f"unexpected hit/miss stats: {stats}")
        if stats.cache_items != 1:
            raise AssertionError(f"unexpected cache item count: {stats}")
        if stats.mapped_bytes != SECURITY.stat().st_size:
            raise AssertionError(f"unexpected mapped byte count: {stats}")


def validate_max_items_lru_eviction() -> None:
    with adpt_v1.AdapterCache(
        max_items=2,
        max_memory_bytes=total_fixture_bytes(*FIXTURES),
    ) as cache:
        security = cache.get(SECURITY)
        code = cache.get(CODE)
        if code.file_descriptor is None:
            raise AssertionError("code adapter should expose fd before eviction")

        cache.get(SECURITY)
        flux = cache.get(FLUX)

        if not security.is_open:
            raise AssertionError("recently used security adapter should remain open")
        if code.is_open:
            raise AssertionError("least-recently used code adapter should be closed")
        if code.file_descriptor is not None:
            raise AssertionError("evicted code adapter should clear its fd")
        if not flux.is_open:
            raise AssertionError("new flux adapter should remain open")

        stats = cache.stats()
        if stats.cache_items != 2 or stats.evictions != 1:
            raise AssertionError(f"unexpected LRU eviction stats: {stats}")
        expected_mapped = SECURITY.stat().st_size + FLUX.stat().st_size
        if stats.mapped_bytes != expected_mapped:
            raise AssertionError(f"unexpected mapped bytes after LRU eviction: {stats}")


def validate_memory_budget_eviction() -> None:
    with adpt_v1.AdapterCache(
        max_items=3,
        max_memory_bytes=CODE.stat().st_size + FLUX.stat().st_size,
    ) as cache:
        security = cache.get(SECURITY)
        if security.file_descriptor is None:
            raise AssertionError("security adapter should expose fd before eviction")

        code = cache.get(CODE)
        flux = cache.get(FLUX)

        if security.is_open:
            raise AssertionError("memory pressure should evict oldest security adapter")
        if security.file_descriptor is not None:
            raise AssertionError("evicted security adapter should clear its fd")
        if not code.is_open or not flux.is_open:
            raise AssertionError("newer adapters should stay cached under memory budget")

        stats = cache.stats()
        if stats.cache_items != 2 or stats.evictions != 1:
            raise AssertionError(f"unexpected memory eviction stats: {stats}")
        if stats.mapped_bytes > stats.max_memory_bytes:
            raise AssertionError(f"cache exceeded memory budget: {stats}")


def validate_oversized_adapter_error() -> None:
    cache = adpt_v1.AdapterCache(max_items=1, max_memory_bytes=1)
    try:
        cache.get(SECURITY)
    except adpt_v1.ADPTParseError as exc:
        if "exceeds cache max_memory_bytes" not in str(exc):
            raise AssertionError(f"unexpected oversized adapter error: {exc}") from exc
    else:
        raise AssertionError("oversized adapter should fail")
    finally:
        cache.close()

    stats = cache.stats()
    if stats.cache_items != 0 or stats.mapped_bytes != 0:
        raise AssertionError(f"oversized adapter should not stay cached: {stats}")


def validate_close_clears_cache() -> None:
    cache = adpt_v1.AdapterCache(
        max_items=3,
        max_memory_bytes=total_fixture_bytes(*FIXTURES),
    )
    adapters = [cache.get(path) for path in FIXTURES]
    cache.close()

    stats = cache.stats()
    if stats.cache_items != 0 or stats.mapped_bytes != 0:
        raise AssertionError(f"cache close should clear accounting: {stats}")
    if any(adapter.is_open for adapter in adapters):
        raise AssertionError("cache close should close all adapters")
    if any(adapter.file_descriptor is not None for adapter in adapters):
        raise AssertionError("cache close should clear adapter file descriptors")


def main() -> int:
    validate_cache_config_errors()
    validate_hit_miss_accounting()
    validate_max_items_lru_eviction()
    validate_memory_budget_eviction()
    validate_oversized_adapter_error()
    validate_close_clears_cache()
    print("adapter cache v0 LRU validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter cache validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
