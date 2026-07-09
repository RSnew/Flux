#!/usr/bin/env python3
"""Run Phase 12.1 router/registry/cache to native C API generation E2E."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "router_registry_cache_native_generate_e2e.json"
DEFAULT_REGISTRY_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
DEFAULT_PROMPT = "Name one legal term about contract law."
TASK_ID = "12.1 Router/Registry/Cache Native Generate E2E"
NATIVE_MAX_SUPPORTED_TOKENS = 8

LAW_ROUTER_RULES: tuple[tuple[str, tuple[tuple[str, float], ...]], ...] = (
    (
        "law",
        (
            ("law", 1.2),
            ("legal", 1.2),
            ("contract", 1.0),
            ("court", 0.9),
            ("statute", 0.8),
            ("liability", 0.8),
            ("term", 0.5),
        ),
    ),
)

TRACE_FIELDS = (
    "schema_version",
    "task_id",
    "created_at",
    "ok",
    "backend",
    "operation",
    "prompt",
    "prompt_hash",
    "max_tokens",
    "limits",
    "registry",
    "router_decision",
    "selected_adapter",
    "cache",
    "model_api",
    "native_generate_detail",
    "benchmark",
    "cleanup",
    "trace_schema",
    "timing_notes",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--registry-root", type=Path, default=DEFAULT_REGISTRY_ROOT)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--tokens", type=int, default=6)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=128)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--top-k", type=int, default=1)
    parser.add_argument("--as-of", default="2026-07-08")
    return parser.parse_args()


def utc_now() -> str:
    return (
        dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def runtime_open_record(model: adpt_v1.Model) -> dict[str, Any]:
    return {
        "ok": True,
        "operation": "Model.open",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "base_path": str(model.base_path),
        "backend_available": model.backend_available,
    }


def cache_stats_json(stats: adpt_v1.AdapterCacheStats) -> dict[str, Any]:
    return {
        "max_items": stats.max_items,
        "max_memory_bytes": stats.max_memory_bytes,
        "cache_items": stats.cache_items,
        "mapped_bytes": stats.mapped_bytes,
        "mapped_mib": stats.mapped_mib,
        "logical_adapter_bytes": stats.logical_adapter_bytes,
        "logical_adapter_mib": stats.logical_adapter_mib,
        "estimated_resident_bytes": stats.estimated_resident_bytes,
        "estimated_resident_mib": stats.estimated_resident_mib,
        "rss_bytes": stats.rss_bytes,
        "rss_mib": stats.rss_mib,
        "hits": stats.hits,
        "misses": stats.misses,
        "evictions": stats.evictions,
    }


def count_by(entries: tuple[adpt_v1.AdapterRegistryEntry, ...], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for entry in entries:
        value = getattr(entry, field)
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def selected_adapter_record(
    entry: adpt_v1.AdapterRegistryEntry,
    adapter: adpt_v1.Adapter,
    *,
    base_path: Path,
    lora_path: Path,
) -> dict[str, Any]:
    bridge = adapter.runtime_bridge
    if bridge is None:
        raise AssertionError("selected adapter must expose runtime_bridge")
    return {
        "adapter_id": adapter.adapter_id,
        "path": str(adapter.path),
        "relative_path": rel_path(adapter.path),
        "bytes": adapter.path.stat().st_size,
        "sha256": adpt_v1.sha256_file(adapter.path),
        "metadata": adapter.metadata,
        "registry_status": entry.status,
        "registry_domain": entry.domain,
        "registry_version": entry.version,
        "registry_valid_from": entry.valid_from,
        "base_model_id": adapter.base_model_id,
        "rank": adapter.rank,
        "dtype": adapter.dtype,
        "runtime_bridge": bridge,
        "approved_real_lora_bridge": {
            "adapter_id": adapter.adapter_id == lora_runner.LORA_ADAPTER_ID,
            "domain": adapter.domain == "law",
            "status": adapter.status == "candidate",
            "base_path": str(base_path),
            "lora_path": str(lora_path),
            "base_bytes": base_path.stat().st_size,
            "lora_bytes": lora_path.stat().st_size,
            "base_sha256": adpt_v1.sha256_file(base_path),
            "lora_sha256": adpt_v1.sha256_file(lora_path),
        },
    }


def verify_selected_law_bridge(adapter: adpt_v1.Adapter) -> tuple[dict[str, Any], Path, Path]:
    if adapter.adapter_id != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError(f"router selected unexpected adapter: {adapter.adapter_id}")
    if adapter.domain != "law" or adapter.status != "candidate":
        raise AssertionError(f"selected adapter domain/status mismatch: {adapter.domain}/{adapter.status}")
    if adapter.base_model_id != lora_runner.BASE_MODEL_ID:
        raise AssertionError(f"selected adapter base mismatch: {adapter.base_model_id}")
    bridge = adapter.runtime_bridge
    if bridge is None:
        raise AssertionError("selected Law LoRA ADPT missing runtime_bridge")
    base_model = bridge.get("base_model")
    if not isinstance(base_model, dict):
        raise AssertionError("selected runtime_bridge missing base_model")
    if base_model["model_id"] != lora_runner.BASE_MODEL_ID:
        raise AssertionError("selected runtime_bridge base model id mismatch")
    base_path = lora_runner.bridge_path(base_model["uri"], label="base GGUF")
    lora_path = lora_runner.bridge_path(bridge["uri"], label="LoRA GGUF")
    lora_runner.verify_file(
        base_path,
        label="base GGUF",
        expected_bytes=lora_runner.BASE_EXPECTED_BYTES,
        expected_sha256=lora_runner.BASE_EXPECTED_SHA256,
    )
    lora_runner.verify_file(
        lora_path,
        label="LoRA GGUF",
        expected_bytes=lora_runner.LORA_EXPECTED_BYTES,
        expected_sha256=lora_runner.LORA_EXPECTED_SHA256,
    )
    if base_model["bytes"] != lora_runner.BASE_EXPECTED_BYTES:
        raise AssertionError("runtime_bridge base byte count drifted")
    if base_model["sha256"] != lora_runner.BASE_EXPECTED_SHA256:
        raise AssertionError("runtime_bridge base sha256 drifted")
    if bridge["bytes"] != lora_runner.LORA_EXPECTED_BYTES:
        raise AssertionError("runtime_bridge LoRA byte count drifted")
    if bridge["sha256"] != lora_runner.LORA_EXPECTED_SHA256:
        raise AssertionError("runtime_bridge LoRA sha256 drifted")
    return bridge, base_path, lora_path


def benchmark_from_runtime(
    *,
    adapter: adpt_v1.Adapter,
    lookup: adpt_v1.AdapterCacheLookup,
    prompt: str,
    model_open_ms: float,
    mmap_ms: float,
    attach_ms: float,
    generate_response: dict[str, Any],
    detach_ms: float,
) -> dict[str, Any]:
    detail = generate_response["llama_cpp_c_api"]
    metrics = detail["metrics"]
    fields = {
        "adapter": adapter.adapter_id,
        "domain": adapter.domain,
        "status": adapter.status,
        "size_mib": adpt_v1.bytes_to_mib(adapter.path.stat().st_size),
        "load_ms": round(model_open_ms + mmap_ms, 6),
        "mmap_ms": round(mmap_ms, 6),
        "prefetch_bytes": lookup.prefetch_result.bytes,
        "prefetch_ms": lookup.prefetch_result.elapsed_ms,
        "attach_ms": round(attach_ms, 6),
        "first_token_ms": metrics["first_token_ms"],
        "generate_ms": metrics["generate_ms"],
        "detach_ms": round(detach_ms, 6),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": lookup.cache_hit,
        "cache_items": lookup.stats.cache_items,
        "mapped_mib": round(metrics["mapped_mib"] + lookup.stats.mapped_mib, 6),
        "rss_mib": metrics["rss_mib"],
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "base_model_id": adapter.base_model_id,
        "prompt_hash": adpt_v1.prompt_sha256(prompt),
        "ok": True,
    }
    benchmark = {field: fields[field] for field in adpt_v1.BENCHMARK_V1_FIELDS}
    adpt_v1.validate_benchmark_v1_record(benchmark)
    return benchmark


def run_trace(args: argparse.Namespace) -> dict[str, Any]:
    if not isinstance(args.prompt, str) or not args.prompt.strip():
        raise ValueError("--prompt must be non-empty")
    if args.tokens <= 0 or args.tokens > NATIVE_MAX_SUPPORTED_TOKENS:
        raise ValueError(f"--tokens must be between 1 and {NATIVE_MAX_SUPPORTED_TOKENS}")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")
    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")
    if args.top_k <= 0:
        raise ValueError("--top-k must be positive")

    validate_real_llama_fixture_pair.validate_files(
        validate_real_llama_fixture_pair.approved_fixture_root()
    )
    if not adpt_v1.llamacpp_c_api_backend_available():
        raise RuntimeError("llama.cpp C API backend is unavailable through pkg-config")

    total_started = time.perf_counter()
    registry_started = time.perf_counter()
    registry = adpt_v1.AdapterRegistry.scan(args.registry_root)
    registry_ms = (time.perf_counter() - registry_started) * 1000.0

    router = adpt_v1.KeywordRouter(
        registry,
        base_model_id=lora_runner.BASE_MODEL_ID,
        rules=LAW_ROUTER_RULES,
        as_of=args.as_of,
    )
    route_started = time.perf_counter()
    domain_candidates = router.score_domains(args.prompt)
    selected_candidates = router.route(args.prompt, top_k=args.top_k)
    route_ms = (time.perf_counter() - route_started) * 1000.0
    if not selected_candidates:
        raise AssertionError("router returned no adapter candidates for prompt")
    selected_candidate = selected_candidates[0]
    selected_entry = registry.get(selected_candidate.adapter_id)

    memory_budget = selected_entry.path.stat().st_size
    cache = adpt_v1.AdapterCache(max_items=1, max_memory_bytes=memory_budget)
    before_cache = cache.stats()
    after_close_cache: adpt_v1.AdapterCacheStats | None = None
    detach: dict[str, Any] | None = None
    adapter_mmap_open_before_cache_close = False
    try:
        mmap_started = time.perf_counter()
        lookup = cache.get_with_accounting(selected_entry.path)
        mmap_ms = (time.perf_counter() - mmap_started) * 1000.0
        adapter = adpt_v1.Adapter.from_mmap(lookup.adapter)
        bridge, base_path, lora_path = verify_selected_law_bridge(adapter)
        base_model = bridge["base_model"]

        model_open_started = time.perf_counter()
        model = adpt_v1.Model.open(
            base_model["uri"],
            base_model_id=base_model["model_id"],
            backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        )
        model_open_ms = (time.perf_counter() - model_open_started) * 1000.0

        attach_started = time.perf_counter()
        attach = model.attach_adapter(adapter, scale=1.0)
        attach_ms = (time.perf_counter() - attach_started) * 1000.0

        generate = model.generate(
            args.prompt,
            max_tokens=args.tokens,
            threads=args.threads,
            ctx_size=args.ctx_size,
            timeout=args.timeout,
        )

        detach_started = time.perf_counter()
        detach = model.detach_adapter(adapter.adapter_id)
        detach_ms = (time.perf_counter() - detach_started) * 1000.0
        adapter_mmap_open_before_cache_close = adapter.is_open

        benchmark = benchmark_from_runtime(
            adapter=adapter,
            lookup=lookup,
            prompt=args.prompt,
            model_open_ms=model_open_ms,
            mmap_ms=mmap_ms,
            attach_ms=attach_ms,
            generate_response=generate,
            detach_ms=detach_ms,
        )
        selected_adapter = selected_adapter_record(
            selected_entry,
            adapter,
            base_path=base_path,
            lora_path=lora_path,
        )
        native_detail = generate["llama_cpp_c_api"]
        model_open = runtime_open_record(model)
        cache_after_lookup = lookup.stats
        total_ms = (time.perf_counter() - total_started) * 1000.0
    finally:
        cache.close()
        after_close_cache = cache.stats()

    if detach is None:
        raise AssertionError("native generation path did not reach detach")
    if detach["attached_adapters"]:
        raise AssertionError("native generation E2E detach must leave no attached adapters")

    record = {
        "schema_version": 1,
        "task_id": TASK_ID,
        "created_at": utc_now(),
        "ok": True,
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "operation": "Router.route -> AdapterRegistry.get -> AdapterCache.get_with_accounting -> Model.generate",
        "prompt": args.prompt,
        "prompt_hash": adpt_v1.prompt_sha256(args.prompt),
        "max_tokens": args.tokens,
        "limits": {
            "native_max_supported_tokens": NATIVE_MAX_SUPPORTED_TOKENS,
            "requested_threads": args.threads,
            "requested_ctx_size": args.ctx_size,
            "timeout_s": float(args.timeout),
            "unbounded_token_stream": False,
        },
        "registry": {
            "root": str(Path(args.registry_root)),
            "entry_count": len(registry.entries),
            "registry_ms": round(registry_ms, 6),
            "count_by_status": count_by(registry.entries, "status"),
            "count_by_domain": count_by(registry.entries, "domain"),
            "selected": {
                "adapter_id": selected_entry.adapter_id,
                "path": str(selected_entry.path),
                "domain": selected_entry.domain,
                "status": selected_entry.status,
                "version": selected_entry.version,
                "base_model_id": selected_entry.base_model_id,
                "valid_from": selected_entry.valid_from,
            },
        },
        "router_decision": {
            "router": "v0_keyword",
            "ruleset": "phase12_law_native_e2e",
            "base_model_id": lora_runner.BASE_MODEL_ID,
            "as_of": args.as_of,
            "top_k": args.top_k,
            "route_ms": round(route_ms, 6),
            "domain_candidates": [candidate.to_json() for candidate in domain_candidates],
            "selected_adapters": [candidate.to_json() for candidate in selected_candidates],
            "selected_adapter_id": selected_candidate.adapter_id,
        },
        "selected_adapter": selected_adapter,
        "cache": {
            "policy": {
                "max_items": 1,
                "max_memory_bytes": memory_budget,
            },
            "before": cache_stats_json(before_cache),
            "lookup": {
                "adapter_id": adapter.adapter_id,
                "path": str(selected_entry.path),
                "cache_hit": lookup.cache_hit,
                "cache_miss": not lookup.cache_hit,
                "mmap_ms": round(mmap_ms, 6),
                "prefetch_bytes": lookup.prefetch_result.bytes,
                "prefetch_ms": lookup.prefetch_result.elapsed_ms,
                "prefetch_range_count": lookup.prefetch_result.range_count,
                "resident_item_accounting": {
                    "cache_items_after_lookup": lookup.stats.cache_items,
                    "mapped_bytes": lookup.adapter.mapped_size,
                    "logical_adapter_bytes": lookup.adapter.logical_adapter_bytes,
                    "estimated_resident_bytes": lookup.adapter.estimated_resident_bytes,
                    "mmap_open": adapter_mmap_open_before_cache_close,
                },
            },
            "after_lookup": cache_stats_json(cache_after_lookup),
            "after_close": cache_stats_json(after_close_cache),
        },
        "model_api": {
            "open": model_open,
            "attach": attach,
            "generate": generate,
            "detach": detach,
        },
        "native_generate_detail": native_detail,
        "benchmark": benchmark,
        "cleanup": {
            "detach_called": True,
            "detach_empty": detach["attached_adapters"] == [],
            "adapter_mmap_open_before_cache_close": adapter_mmap_open_before_cache_close,
            "cache_empty_after_close": after_close_cache.cache_items == 0,
            "cache_mapped_bytes_after_close": after_close_cache.mapped_bytes,
            "fallback_backend": native_detail["fallback_backend"],
            "native_cleanup_order": native_detail["cleanup_order"],
            "active_lora_count_after_detach": 0
            if detach["attached_adapters"] == []
            else len(detach["attached_adapters"]),
        },
        "trace_schema": {
            "fields": list(TRACE_FIELDS),
            "benchmark_fields": list(adpt_v1.BENCHMARK_V1_FIELDS),
        },
        "timing_notes": (
            "12.1 routes the prompt through the existing KeywordRouter and "
            "AdapterRegistry, opens the selected Law LoRA ADPT through "
            "AdapterCache/MMapAdapter semantics, then uses backend=llama.cpp-c-api "
            "for Model.open -> attach_adapter -> generate -> detach_adapter. "
            "The native C API detail has fallback_backend=null and no CLI "
            "fallback command."
        ),
    }
    ordered = {field: record[field] for field in TRACE_FIELDS}
    return ordered


def main() -> int:
    args = parse_args()
    record = run_trace(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"router/registry/cache native generate E2E ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        RuntimeError,
        ValueError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"router/registry/cache native generate E2E failed: {exc}", flush=True)
        raise SystemExit(1)
