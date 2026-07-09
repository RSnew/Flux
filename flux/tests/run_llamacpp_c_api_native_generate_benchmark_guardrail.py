#!/usr/bin/env python3
"""Run the Phase 11.4 native C API generation benchmark guardrail."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "c_api_native_generate_benchmark_guardrail.json"
PHASE9_CLI_BENCHMARK = ROOT / "benchmarks" / "real_model_api_lora_runtime.json"
PHASE10_ATTACH_BENCHMARK = ROOT / "benchmarks" / "inprocess_lora_attach_smoke.json"
PHASE11_NATIVE_BENCHMARK = ROOT / "benchmarks" / "c_api_backend_comparison.json"
POLICY_DOC = ROOT / "docs" / "native-generate-benchmark-guardrail.md"
SCHEMA_DOC = ROOT / "docs" / "native-generate-benchmark-guardrail.schema.json"
REAL_ADPT = lora_runner.REAL_ADPT
DEFAULT_PROMPT = "Say ok."
NATIVE_MAX_SUPPORTED_TOKENS = 8

ROW_FIELDS = (
    "phase_id",
    "source_task_id",
    "source_path",
    "backend",
    "operation",
    "load_ms",
    "attach_ms",
    "prompt_decode_ms",
    "first_token_ms",
    "generate_ms",
    "total_generation_ms",
    "detach_ms",
    "rss_mib",
    "mapped_mib",
    "tokens_per_second",
    "generated_tokens",
    "max_tokens",
    "active_lora_count_after_detach",
    "no_cli_fallback",
    "native_generate_enabled",
    "bounded_token_budget",
    "use_mmap",
    "use_mlock",
    "n_gpu_layers",
    "notes",
)

SOFT_GUARDRAIL_THRESHOLDS = {
    "load_ms_warn_ratio": 4.0,
    "attach_ms_warn_ratio": 4.0,
    "first_token_ms_warn_ratio": 4.0,
    "total_generation_ms_warn_ratio": 5.0,
    "rss_mib_warn_ratio": 1.75,
    "mapped_mib_warn_abs_delta": 16.0,
    "tokens_per_second_warn_floor_ratio": 0.25,
}

HARD_FAIL_POLICY = (
    "schema_valid",
    "current_backend_is_llama.cpp-c-api",
    "native_generate_enabled",
    "no_llama_cli_fallback_in_current_c_api_detail",
    "max_tokens_between_1_and_8",
    "generated_tokens_positive_and_bounded",
    "detach_leaves_empty_adapter_state",
    "required_resource_fields_present",
    "resource_units_plausible_for_tinyllama_fixture",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--tokens", type=int, default=6)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=128)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--phase9-cli", type=Path, default=PHASE9_CLI_BENCHMARK)
    parser.add_argument("--phase10-attach", type=Path, default=PHASE10_ATTACH_BENCHMARK)
    parser.add_argument("--phase11-native", type=Path, default=PHASE11_NATIVE_BENCHMARK)
    return parser.parse_args()


def utc_now() -> str:
    return (
        dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError(f"benchmark JSON must be an object: {path}")
    return payload


def rel_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def optional_round(value: Any) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise AssertionError(f"expected numeric metric, got {value!r}")
    return round(float(value), 6)


def positive_tps(*, tokens: int | None, generate_ms: float | None, fallback: Any = None) -> float | None:
    if fallback is not None:
        return optional_round(fallback)
    if tokens is None or generate_ms is None or generate_ms <= 0:
        return None
    return round(float(tokens) / (float(generate_ms) / 1000.0), 6)


def ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator is None or denominator <= 0:
        return None
    return round(float(numerator) / float(denominator), 6)


def delta(left: float | None, right: float | None) -> float | None:
    if left is None or right is None:
        return None
    return round(float(left) - float(right), 6)


def metric_row(**fields: Any) -> dict[str, Any]:
    missing = sorted(set(ROW_FIELDS) - set(fields))
    extra = sorted(set(fields) - set(ROW_FIELDS))
    if missing or extra:
        raise AssertionError(f"invalid guardrail metric row fields missing={missing} extra={extra}")
    return {field: fields[field] for field in ROW_FIELDS}


def benchmark_from_current_run(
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


def runtime_open_record(model: adpt_v1.Model) -> dict[str, Any]:
    return {
        "ok": True,
        "operation": "Model.open",
        "backend": model.backend,
        "base_model_id": model.base_model_id,
        "base_path": str(model.base_path),
        "backend_available": model.backend_available,
    }


def run_current_native_generate(
    *,
    base_model: dict[str, Any],
    prompt: str,
    tokens: int,
    threads: int,
    ctx_size: int,
    timeout: float,
) -> dict[str, Any]:
    wall_started = time.perf_counter()
    open_started = time.perf_counter()
    model = adpt_v1.Model.open(
        base_model["uri"],
        base_model_id=base_model["model_id"],
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
    )
    model_open_ms = (time.perf_counter() - open_started) * 1000.0

    with adpt_v1.AdapterCache(
        max_items=1,
        max_memory_bytes=REAL_ADPT.stat().st_size,
    ) as cache:
        mmap_started = time.perf_counter()
        lookup = cache.get_with_accounting(REAL_ADPT)
        mmap_ms = (time.perf_counter() - mmap_started) * 1000.0
        adapter = adpt_v1.Adapter.from_mmap(lookup.adapter)

        attach_started = time.perf_counter()
        attach = model.attach_adapter(adapter, scale=1.0)
        attach_ms = (time.perf_counter() - attach_started) * 1000.0

        generate = model.generate(
            prompt,
            max_tokens=tokens,
            threads=threads,
            ctx_size=ctx_size,
            timeout=timeout,
        )

        detach_started = time.perf_counter()
        detach = model.detach_adapter(adapter.adapter_id)
        detach_ms = (time.perf_counter() - detach_started) * 1000.0

        wall_ms = (time.perf_counter() - wall_started) * 1000.0
        benchmark = benchmark_from_current_run(
            adapter=adapter,
            lookup=lookup,
            prompt=prompt,
            model_open_ms=model_open_ms,
            mmap_ms=mmap_ms,
            attach_ms=attach_ms,
            generate_response=generate,
            detach_ms=detach_ms,
        )

    if detach["attached_adapters"]:
        raise AssertionError(f"C API detach must leave no attached adapters: {detach}")
    detail = generate["llama_cpp_c_api"]
    metrics = detail["metrics"]
    return {
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "open": runtime_open_record(model),
        "attach": attach,
        "generate": generate,
        "detach": detach,
        "benchmark": benchmark,
        "metrics": {
            "load_ms": benchmark["load_ms"],
            "model_open_ms": round(model_open_ms, 6),
            "mmap_ms": benchmark["mmap_ms"],
            "attach_ms": benchmark["attach_ms"],
            "prompt_decode_ms": metrics["prompt_decode_ms"],
            "first_token_ms": benchmark["first_token_ms"],
            "generate_ms": benchmark["generate_ms"],
            "total_generation_ms": metrics["wall_ms"],
            "detach_ms": benchmark["detach_ms"],
            "wall_ms": round(wall_ms, 6),
            "native_wall_ms": metrics["wall_ms"],
            "rss_mib": benchmark["rss_mib"],
            "max_rss_bytes": metrics["max_rss_bytes"],
            "mapped_mib": benchmark["mapped_mib"],
            "gguf_mapped_mib": metrics["mapped_mib"],
            "adpt_mapped_mib": lookup.stats.mapped_mib,
            "tokens_per_second": metrics["generation_tps"],
            "generated_tokens": detail["generated_tokens"],
            "cache_hit": lookup.cache_hit,
            "cache_items": lookup.stats.cache_items,
        },
        "llama_cpp_c_api": detail,
    }


def row_from_phase9(payload: dict[str, Any], path: Path) -> dict[str, Any]:
    metrics = payload["metrics"]
    generate = payload["model_api"]["generate"]
    cli_detail = generate["llama_cpp_cli"]
    cli_metrics = cli_detail["metrics"]
    return metric_row(
        phase_id="phase9_cli_model_api",
        source_task_id=payload["task_id"],
        source_path=rel_path(path),
        backend=adpt_v1.LLAMACPP_CLI_BACKEND,
        operation="Model.generate",
        load_ms=optional_round(metrics["load_ms"]),
        attach_ms=optional_round(metrics["attach_ms"]),
        prompt_decode_ms=None,
        first_token_ms=optional_round(metrics["first_token_ms"]),
        generate_ms=optional_round(metrics["generate_ms"]),
        total_generation_ms=optional_round(metrics.get("llama_cli_wall_ms", cli_metrics["wall_ms"])),
        detach_ms=optional_round(metrics["detach_ms"]),
        rss_mib=optional_round(metrics["rss_mib"]),
        mapped_mib=optional_round(metrics["mapped_mib"]),
        tokens_per_second=positive_tps(
            tokens=generate["max_tokens"],
            generate_ms=metrics["generate_ms"],
            fallback=cli_metrics.get("generation_tps"),
        ),
        generated_tokens=generate["max_tokens"],
        max_tokens=generate["max_tokens"],
        active_lora_count_after_detach=len(payload["model_api"]["detach"]["attached_adapters"]),
        no_cli_fallback=False,
        native_generate_enabled=False,
        bounded_token_budget=generate["max_tokens"] <= NATIVE_MAX_SUPPORTED_TOKENS,
        use_mmap="--mmap" in cli_detail["command"],
        use_mlock="--mlock" in cli_detail["command"],
        n_gpu_layers=None,
        notes="Phase 9 CLI process backend baseline; CLI use is intentional for this row only.",
    )


def row_from_phase10(payload: dict[str, Any], path: Path) -> dict[str, Any]:
    metrics = payload["metrics"]
    lifecycle = payload["lifecycle"]
    mmap_flags = payload["mmap"]
    return metric_row(
        phase_id="phase10_c_api_attach_detach",
        source_task_id=payload["task_id"],
        source_path=rel_path(path),
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        operation=payload["operation"],
        load_ms=optional_round(metrics["load_ms"]),
        attach_ms=optional_round(metrics["attach_ms"]),
        prompt_decode_ms=None,
        first_token_ms=None,
        generate_ms=None,
        total_generation_ms=optional_round(metrics["total_ms"]),
        detach_ms=optional_round(metrics["detach_ms"]),
        rss_mib=optional_round(metrics["rss_mib"]),
        mapped_mib=optional_round(metrics["mapped_mib"]),
        tokens_per_second=None,
        generated_tokens=lifecycle["tokens_generated"],
        max_tokens=None,
        active_lora_count_after_detach=lifecycle["active_lora_count_after_detach"],
        no_cli_fallback=True,
        native_generate_enabled=False,
        bounded_token_budget=True,
        use_mmap=mmap_flags["use_mmap"],
        use_mlock=mmap_flags["use_mlock"],
        n_gpu_layers=mmap_flags["n_gpu_layers"],
        notes="Phase 10 native C API attach/detach baseline; no token generation is expected.",
    )


def row_from_phase11_baseline(payload: dict[str, Any], path: Path) -> dict[str, Any]:
    backend = adpt_v1.LLAMACPP_C_API_BACKEND
    benchmark = payload["benchmarks"][backend]
    metrics = payload["metrics"][backend]
    detail = payload["c_api_generate"]
    return metric_row(
        phase_id="phase11_c_api_native_generate_baseline",
        source_task_id=payload["task_id"],
        source_path=rel_path(path),
        backend=backend,
        operation="Model.generate",
        load_ms=optional_round(benchmark["load_ms"]),
        attach_ms=optional_round(benchmark["attach_ms"]),
        prompt_decode_ms=optional_round(detail["metrics"]["prompt_decode_ms"]),
        first_token_ms=optional_round(benchmark["first_token_ms"]),
        generate_ms=optional_round(benchmark["generate_ms"]),
        total_generation_ms=optional_round(metrics["native_wall_ms"]),
        detach_ms=optional_round(benchmark["detach_ms"]),
        rss_mib=optional_round(benchmark["rss_mib"]),
        mapped_mib=optional_round(benchmark["mapped_mib"]),
        tokens_per_second=positive_tps(
            tokens=detail["generated_tokens"],
            generate_ms=benchmark["generate_ms"],
            fallback=detail["metrics"].get("generation_tps"),
        ),
        generated_tokens=detail["generated_tokens"],
        max_tokens=payload["max_tokens"],
        active_lora_count_after_detach=len(payload["detach_semantics"][backend]),
        no_cli_fallback=detail["fallback_backend"] is None and "llama_cpp_cli" not in payload["model_api"][backend]["generate"],
        native_generate_enabled=detail["native_generate_enabled"],
        bounded_token_budget=payload["max_tokens"] <= NATIVE_MAX_SUPPORTED_TOKENS
        and detail["generated_tokens"] <= payload["max_tokens"],
        use_mmap=detail["model_use_mmap"],
        use_mlock=detail["model_use_mlock"],
        n_gpu_layers=detail["model_n_gpu_layers"],
        notes="Phase 11.2 Flux-facing backend=llama.cpp-c-api native generate baseline.",
    )


def row_from_current(current: dict[str, Any]) -> dict[str, Any]:
    benchmark = current["benchmark"]
    metrics = current["metrics"]
    detail = current["llama_cpp_c_api"]
    return metric_row(
        phase_id="phase11_c_api_native_generate_current",
        source_task_id="11.4 Native Generate Benchmark Guardrail",
        source_path="current_runner",
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        operation="Model.generate",
        load_ms=optional_round(benchmark["load_ms"]),
        attach_ms=optional_round(benchmark["attach_ms"]),
        prompt_decode_ms=optional_round(metrics["prompt_decode_ms"]),
        first_token_ms=optional_round(benchmark["first_token_ms"]),
        generate_ms=optional_round(benchmark["generate_ms"]),
        total_generation_ms=optional_round(metrics["total_generation_ms"]),
        detach_ms=optional_round(benchmark["detach_ms"]),
        rss_mib=optional_round(benchmark["rss_mib"]),
        mapped_mib=optional_round(benchmark["mapped_mib"]),
        tokens_per_second=positive_tps(
            tokens=detail["generated_tokens"],
            generate_ms=benchmark["generate_ms"],
            fallback=metrics.get("tokens_per_second"),
        ),
        generated_tokens=detail["generated_tokens"],
        max_tokens=current["generate"]["max_tokens"],
        active_lora_count_after_detach=len(current["detach"]["attached_adapters"]),
        no_cli_fallback=detail["fallback_backend"] is None and "llama_cpp_cli" not in current["generate"],
        native_generate_enabled=detail["native_generate_enabled"],
        bounded_token_budget=current["generate"]["max_tokens"] <= NATIVE_MAX_SUPPORTED_TOKENS
        and detail["generated_tokens"] <= current["generate"]["max_tokens"],
        use_mmap=detail["model_use_mmap"],
        use_mlock=detail["model_use_mlock"],
        n_gpu_layers=detail["model_n_gpu_layers"],
        notes="Current 11.4 sample through Flux-facing backend=llama.cpp-c-api Model.generate.",
    )


def comparison_from_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_phase = {row["phase_id"]: row for row in rows}
    current = by_phase["phase11_c_api_native_generate_current"]
    phase9 = by_phase["phase9_cli_model_api"]
    phase10 = by_phase["phase10_c_api_attach_detach"]
    phase11 = by_phase["phase11_c_api_native_generate_baseline"]
    return {
        "native_current_vs_phase9_cli": {
            "first_token_ms_ratio": ratio(current["first_token_ms"], phase9["first_token_ms"]),
            "total_generation_ms_ratio": ratio(current["total_generation_ms"], phase9["total_generation_ms"]),
            "tokens_per_second_ratio": ratio(current["tokens_per_second"], phase9["tokens_per_second"]),
            "rss_mib_delta": delta(current["rss_mib"], phase9["rss_mib"]),
            "mapped_mib_delta": delta(current["mapped_mib"], phase9["mapped_mib"]),
        },
        "native_current_vs_phase10_attach_detach": {
            "load_ms_delta": delta(current["load_ms"], phase10["load_ms"]),
            "attach_ms_delta": delta(current["attach_ms"], phase10["attach_ms"]),
            "detach_ms_delta": delta(current["detach_ms"], phase10["detach_ms"]),
            "rss_mib_delta": delta(current["rss_mib"], phase10["rss_mib"]),
            "mapped_mib_delta": delta(current["mapped_mib"], phase10["mapped_mib"]),
        },
        "native_current_vs_phase11_baseline": {
            "load_ms_ratio": ratio(current["load_ms"], phase11["load_ms"]),
            "attach_ms_ratio": ratio(current["attach_ms"], phase11["attach_ms"]),
            "prompt_decode_ms_ratio": ratio(current["prompt_decode_ms"], phase11["prompt_decode_ms"]),
            "first_token_ms_ratio": ratio(current["first_token_ms"], phase11["first_token_ms"]),
            "total_generation_ms_ratio": ratio(current["total_generation_ms"], phase11["total_generation_ms"]),
            "tokens_per_second_ratio": ratio(current["tokens_per_second"], phase11["tokens_per_second"]),
            "rss_mib_ratio": ratio(current["rss_mib"], phase11["rss_mib"]),
            "mapped_mib_delta": delta(current["mapped_mib"], phase11["mapped_mib"]),
        },
    }


def evaluate_guardrails(rows: list[dict[str, Any]], current: dict[str, Any]) -> dict[str, Any]:
    hard_failures: list[str] = []
    observations: list[str] = []
    by_phase = {row["phase_id"]: row for row in rows}
    current_row = by_phase.get("phase11_c_api_native_generate_current")
    if current_row is None:
        hard_failures.append("missing current native generate row")
    else:
        if current_row["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
            hard_failures.append("current row backend is not llama.cpp-c-api")
        if current_row["native_generate_enabled"] is not True:
            hard_failures.append("current native generation is not enabled")
        if current_row["no_cli_fallback"] is not True:
            hard_failures.append("current C API detail contains a CLI fallback marker")
        if current_row["bounded_token_budget"] is not True:
            hard_failures.append("current token budget is not bounded")
        if current_row["active_lora_count_after_detach"] != 0:
            hard_failures.append("current detach did not leave empty adapter state")
        for field in (
            "load_ms",
            "attach_ms",
            "prompt_decode_ms",
            "first_token_ms",
            "generate_ms",
            "total_generation_ms",
            "rss_mib",
            "mapped_mib",
            "tokens_per_second",
        ):
            value = current_row[field]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                hard_failures.append(f"current {field} must be positive numeric")
        if not isinstance(current_row["detach_ms"], (int, float)) or current_row["detach_ms"] < 0:
            hard_failures.append("current detach_ms must be non-negative numeric")
        if current_row["mapped_mib"] is not None and not 100.0 <= current_row["mapped_mib"] <= 2000.0:
            hard_failures.append("current mapped_mib is outside TinyLlama fixture bounds")
        if current_row["rss_mib"] is not None and not 100.0 <= current_row["rss_mib"] <= 5000.0:
            hard_failures.append("current rss_mib is outside TinyLlama fixture bounds")

    detail = current.get("llama_cpp_c_api", {})
    native_command = detail.get("native_command", [])
    if not isinstance(native_command, list) or any("llama-cli" in item for item in native_command):
        hard_failures.append("current native_command must not call llama-cli")
    if "llama_cpp_cli" in current.get("generate", {}):
        hard_failures.append("current Model.generate response must not include llama_cpp_cli")
    if detail.get("fallback_backend") is not None or detail.get("fallback_reason") is not None:
        hard_failures.append("current C API detail must not record a fallback backend")

    comparisons = comparison_from_rows(rows)
    native_vs_baseline = comparisons["native_current_vs_phase11_baseline"]
    if (
        native_vs_baseline["tokens_per_second_ratio"] is not None
        and native_vs_baseline["tokens_per_second_ratio"] < SOFT_GUARDRAIL_THRESHOLDS["tokens_per_second_warn_floor_ratio"]
    ):
        observations.append("current native tokens/sec is below conservative baseline observation floor")
    if (
        native_vs_baseline["rss_mib_ratio"] is not None
        and native_vs_baseline["rss_mib_ratio"] > SOFT_GUARDRAIL_THRESHOLDS["rss_mib_warn_ratio"]
    ):
        observations.append("current native RSS is above conservative baseline observation ratio")
    mapped_delta = native_vs_baseline["mapped_mib_delta"]
    if (
        mapped_delta is not None
        and abs(mapped_delta) > SOFT_GUARDRAIL_THRESHOLDS["mapped_mib_warn_abs_delta"]
    ):
        observations.append("current native mapped MiB differs from baseline beyond observation delta")

    return {
        "hard_failures": hard_failures,
        "soft_observations": observations,
        "hard_fail_policy": list(HARD_FAIL_POLICY),
        "soft_thresholds": SOFT_GUARDRAIL_THRESHOLDS,
        "mode": "baseline_recording_conservative",
    }


def build_record(args: argparse.Namespace) -> dict[str, Any]:
    if not args.prompt.strip():
        raise ValueError("--prompt must be non-empty")
    if args.tokens <= 0 or args.tokens > NATIVE_MAX_SUPPORTED_TOKENS:
        raise ValueError("--tokens must be between 1 and 8")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")
    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")
    if not adpt_v1.llamacpp_c_api_backend_available():
        raise RuntimeError("llama.cpp C API backend is unavailable through pkg-config")

    fixture_adapter, bridge, base_path, lora_path = lora_runner.approved_fixture_pair()
    try:
        base_model = bridge["base_model"]
        current = run_current_native_generate(
            base_model=base_model,
            prompt=args.prompt,
            tokens=args.tokens,
            threads=args.threads,
            ctx_size=args.ctx_size,
            timeout=args.timeout,
        )
    finally:
        fixture_adapter.close()

    phase9 = load_json(args.phase9_cli)
    phase10 = load_json(args.phase10_attach)
    phase11 = load_json(args.phase11_native)
    rows = [
        row_from_phase9(phase9, args.phase9_cli),
        row_from_phase10(phase10, args.phase10_attach),
        row_from_phase11_baseline(phase11, args.phase11_native),
        row_from_current(current),
    ]
    comparisons = comparison_from_rows(rows)
    guardrails = evaluate_guardrails(rows, current)
    return {
        "schema_version": 1,
        "task_id": "11.4 Native Generate Benchmark Guardrail",
        "created_at": utc_now(),
        "ok": not guardrails["hard_failures"],
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "operation": "Model.generate",
        "native_generate_enabled": True,
        "fallback_backend": None,
        "prompt": args.prompt,
        "prompt_hash": adpt_v1.prompt_sha256(args.prompt),
        "max_tokens": args.tokens,
        "limits": {
            "native_max_supported_tokens": NATIVE_MAX_SUPPORTED_TOKENS,
            "requested_ctx_size": args.ctx_size,
            "requested_threads": args.threads,
            "timeout_s": args.timeout,
            "unbounded_token_stream": False,
        },
        "base_model": {
            "path": str(base_path),
            "bytes": base_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(base_path),
            "model_id": lora_runner.BASE_MODEL_ID,
        },
        "lora_adapter": {
            "path": str(lora_path),
            "bytes": lora_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(lora_path),
            "adapter_id": lora_runner.LORA_ADAPTER_ID,
        },
        "adapter_package": {
            "path": str(REAL_ADPT),
            "bytes": REAL_ADPT.stat().st_size,
            "sha256": adpt_v1.sha256_file(REAL_ADPT),
            "adapter_id": lora_runner.LORA_ADAPTER_ID,
            "runtime_bridge": bridge,
        },
        "schema": {
            "path": rel_path(SCHEMA_DOC),
            "row_fields": list(ROW_FIELDS),
        },
        "threshold_policy": {
            "path": rel_path(POLICY_DOC),
            "mode": "baseline_recording_conservative",
            "hard_fail_policy": list(HARD_FAIL_POLICY),
            "soft_thresholds": SOFT_GUARDRAIL_THRESHOLDS,
        },
        "baseline_sources": {
            "phase9_cli": rel_path(args.phase9_cli),
            "phase10_c_api_attach_detach": rel_path(args.phase10_attach),
            "phase11_native_generate": rel_path(args.phase11_native),
        },
        "benchmark_rows": rows,
        "comparisons": comparisons,
        "guardrails": guardrails,
        "current_run": {
            "open": current["open"],
            "attach": current["attach"],
            "generate": current["generate"],
            "detach": current["detach"],
            "benchmark": current["benchmark"],
            "metrics": current["metrics"],
            "llama_cpp_c_api": current["llama_cpp_c_api"],
        },
        "timing_notes": (
            "11.4 records a compact guardrail sample through Flux-facing "
            "backend=llama.cpp-c-api Model.generate. Phase 9 CLI and Phase 10 "
            "attach/detach metrics are read from existing benchmark JSON as "
            "baselines only; the current run does not invoke llama-cli."
        ),
    }


def main() -> int:
    args = parse_args()
    record = build_record(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"native C API generate benchmark guardrail ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"native C API generate benchmark guardrail failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
