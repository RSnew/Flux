#!/usr/bin/env python3
"""Validate adapter routing telemetry JSONL schema and writer."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs" / "adapter-routing-telemetry-v1.schema.json"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
EXPECTED = FIXTURE_ROOT / "expected_security_routing_telemetry.jsonl"
BASE = "qwen2.5-1.5b"
AS_OF = "2026-07-31"
PROMPT = "password hashing audit"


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
    return adapter, adpt_v1.AdapterCacheLookup(adapter=adapter, cache_hit=False, stats=stats)


def build_event() -> dict[str, Any]:
    registry = adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT)
    backend = adpt_v1.FakeTaskEmbeddingBackend()
    router = adpt_v1.EmbeddingRouter(
        registry,
        base_model_id=BASE,
        embedding_backend=backend,
        as_of=AS_OF,
    )
    domain_candidates = router.score_domains(PROMPT)
    selected = router.route(PROMPT, top_k=1)
    if not selected:
        raise AssertionError("security telemetry prompt selected no adapters")
    if selected[0].adapter_id != "security_stable_v1":
        raise AssertionError(f"expected security_stable_v1, got {selected[0].adapter_id}")

    adapter, lookup = deterministic_lookup()
    try:
        return adpt_v1.routing_telemetry_v1_event(
            request_id="req_security_smoke_001",
            created_at="2026-07-08T00:00:00Z",
            router="v1_embedding_stub",
            backend=backend.name,
            base_model_id=BASE,
            prompt=PROMPT,
            top_k=1,
            domain_candidates=domain_candidates,
            selected_adapters=selected,
            cache_hits={lookup.adapter.metadata["adapter_id"]: lookup.cache_hit},
            cache_stats=lookup.stats,
            route_ms=1.5,
            registry_ms=0.25,
            cache_ms=0.75,
            attach_ms=0.0,
            total_ms=2.5,
        )
    finally:
        adapter.close()


def golden_text() -> str:
    return adpt_v1.routing_telemetry_v1_jsonl([build_event()])


def validate_schema() -> None:
    schema = load_json(SCHEMA_PATH)
    required = schema.get("required")
    if required != list(adpt_v1.ROUTING_TELEMETRY_V1_FIELDS):
        raise AssertionError(f"schema required fields mismatch: {required}")
    properties = schema.get("properties", {})
    missing_properties = set(adpt_v1.ROUTING_TELEMETRY_V1_FIELDS) - set(properties)
    if missing_properties:
        raise AssertionError(f"schema missing properties: {sorted(missing_properties)}")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("routing telemetry schema must reject additional properties")


def validate_golden_writer() -> None:
    event = build_event()
    adpt_v1.validate_routing_telemetry_v1_event(event)
    generated = adpt_v1.routing_telemetry_v1_jsonl([event])
    expected = EXPECTED.read_text(encoding="utf-8")
    if generated != expected:
        raise AssertionError("routing telemetry JSONL differs from golden fixture")

    with tempfile.TemporaryDirectory(prefix="routing-telemetry-") as temp_dir:
        output = Path(temp_dir) / "routing.jsonl"
        adpt_v1.write_routing_telemetry_jsonl([event], output)
        if output.read_text(encoding="utf-8") != expected:
            raise AssertionError("write_routing_telemetry_jsonl output differs from golden")


def validate_negative_events() -> None:
    event = build_event()

    missing = dict(event)
    missing.pop("selected_adapters")
    try:
        adpt_v1.validate_routing_telemetry_v1_event(missing)
    except ValueError as exc:
        if "missing field: selected_adapters" not in str(exc):
            raise AssertionError(f"unexpected missing-field error: {exc}") from exc
    else:
        raise AssertionError("missing selected_adapters should fail")

    extra = dict(event)
    extra["prompt"] = PROMPT
    try:
        adpt_v1.validate_routing_telemetry_v1_event(extra)
    except ValueError as exc:
        if "unexpected field: prompt" not in str(exc):
            raise AssertionError(f"unexpected extra-field error: {exc}") from exc
    else:
        raise AssertionError("extra prompt field should fail")

    bad_latency = json.loads(json.dumps(event))
    bad_latency["latency_ms"]["route_ms"] = -0.1
    try:
        adpt_v1.validate_routing_telemetry_v1_event(bad_latency)
    except ValueError as exc:
        if "latency_ms.route_ms must be non-negative" not in str(exc):
            raise AssertionError(f"unexpected latency error: {exc}") from exc
    else:
        raise AssertionError("negative route_ms should fail")

    bad_selected = json.loads(json.dumps(event))
    bad_selected["selected_adapters"][0].pop("cache_hit")
    try:
        adpt_v1.validate_routing_telemetry_v1_event(bad_selected)
    except ValueError as exc:
        if "missing field: cache_hit" not in str(exc):
            raise AssertionError(f"unexpected cache_hit error: {exc}") from exc
    else:
        raise AssertionError("selected adapter without cache_hit should fail")

    registry = adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT)
    router = adpt_v1.EmbeddingRouter(registry, base_model_id=BASE, as_of=AS_OF)
    selected = router.route(PROMPT, top_k=1)
    try:
        adpt_v1.routing_telemetry_v1_event(
            request_id="req_missing_cache_state",
            created_at="2026-07-08T00:00:00Z",
            router="v1_embedding_stub",
            backend="fake-task-embedding-v1",
            base_model_id=BASE,
            prompt=PROMPT,
            top_k=1,
            domain_candidates=router.score_domains(PROMPT),
            selected_adapters=selected,
            cache_hits={},
            cache_stats=None,
            route_ms=1.0,
        )
    except ValueError as exc:
        if "missing cache hit state for adapter: security_stable_v1" not in str(exc):
            raise AssertionError(f"unexpected missing cache state error: {exc}") from exc
    else:
        raise AssertionError("missing cache hit state should fail")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-golden", action="store_true")
    args = parser.parse_args(argv)
    if args.print_golden:
        sys.stdout.write(golden_text())
        return 0

    validate_schema()
    validate_golden_writer()
    validate_negative_events()
    print("routing telemetry validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, adpt_v1.ADPTParseError) as exc:
        print(f"routing telemetry validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
