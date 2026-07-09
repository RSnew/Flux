#!/usr/bin/env python3
"""Run the Phase 11.2 CLI vs native llama.cpp C API backend comparison."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "c_api_backend_comparison.json"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)
DEFAULT_PROMPT = "Say ok."


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--tokens", type=int, default=6)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=128)
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser.parse_args()


def llama_version(llama_cli: str, env: dict[str, str]) -> str:
    output = subprocess.check_output(
        [llama_cli, "--version"],
        cwd=ROOT,
        env=env,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=10,
    )
    version_lines = [
        line
        for line in output.splitlines()
        if line.startswith("version:") or line.startswith("built with")
    ]
    return "\n".join(version_lines) if version_lines else output.strip()


def backend_generate_detail(backend: str, generate: dict[str, Any]) -> dict[str, Any]:
    if backend == adpt_v1.LLAMACPP_CLI_BACKEND:
        return generate["llama_cpp_cli"]
    if backend == adpt_v1.LLAMACPP_C_API_BACKEND:
        return generate["llama_cpp_c_api"]
    raise AssertionError(f"unsupported backend for comparison: {backend}")


def runtime_flags(backend: str, detail: dict[str, Any]) -> dict[str, Any]:
    if backend == adpt_v1.LLAMACPP_CLI_BACKEND:
        command = detail["command"]
        return {
            "use_mmap": "--mmap" in command,
            "use_mlock": "--mlock" in command,
            "n_gpu_layers": None,
        }
    if backend == adpt_v1.LLAMACPP_C_API_BACKEND:
        return {
            "use_mmap": detail["model_use_mmap"],
            "use_mlock": detail["model_use_mlock"],
            "n_gpu_layers": detail["model_n_gpu_layers"],
        }
    raise AssertionError(f"unsupported backend for runtime flags: {backend}")


def benchmark_from_runtime(
    *,
    backend: str,
    adapter: adpt_v1.Adapter,
    lookup: adpt_v1.AdapterCacheLookup,
    prompt: str,
    load_ms: float,
    mmap_ms: float,
    attach_ms: float,
    generate_response: dict[str, Any],
    detach_ms: float,
) -> dict[str, Any]:
    detail = backend_generate_detail(backend, generate_response)
    metrics = detail["metrics"]
    fields = {
        "adapter": adapter.adapter_id,
        "domain": adapter.domain,
        "status": adapter.status,
        "size_mib": adpt_v1.bytes_to_mib(adapter.path.stat().st_size),
        "load_ms": round(load_ms, 6),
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
        "backend": backend,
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


def run_backend(
    *,
    backend: str,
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
        backend=backend,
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
        benchmark = benchmark_from_runtime(
            backend=backend,
            adapter=adapter,
            lookup=lookup,
            prompt=prompt,
            load_ms=model_open_ms + mmap_ms,
            mmap_ms=mmap_ms,
            attach_ms=attach_ms,
            generate_response=generate,
            detach_ms=detach_ms,
        )

    if detach["attached_adapters"]:
        raise AssertionError(f"{backend} detach must leave no attached adapters: {detach}")

    detail = backend_generate_detail(backend, generate)
    metrics = detail["metrics"]
    return {
        "backend": backend,
        "open": runtime_open_record(model),
        "attach": attach,
        "generate": generate,
        "detach": detach,
        "generated_text": generate["text"],
        "benchmark": benchmark,
        "metrics": {
            "load_ms": benchmark["load_ms"],
            "model_open_ms": round(model_open_ms, 6),
            "mmap_ms": benchmark["mmap_ms"],
            "attach_ms": benchmark["attach_ms"],
            "first_token_ms": benchmark["first_token_ms"],
            "generate_ms": benchmark["generate_ms"],
            "detach_ms": benchmark["detach_ms"],
            "wall_ms": round(wall_ms, 6),
            "native_wall_ms" if backend == adpt_v1.LLAMACPP_C_API_BACKEND else "process_wall_ms": metrics["wall_ms"],
            "rss_mib": benchmark["rss_mib"],
            "max_rss_bytes": metrics["max_rss_bytes"],
            "mapped_mib": benchmark["mapped_mib"],
            "gguf_mapped_mib": metrics["mapped_mib"],
            "adpt_mapped_mib": lookup.stats.mapped_mib,
            "cache_hit": lookup.cache_hit,
            "cache_items": lookup.stats.cache_items,
        },
        "llama_cpp_detail": detail,
    }


def run_comparison(args: argparse.Namespace) -> dict[str, Any]:
    if args.tokens <= 0:
        raise ValueError("--tokens must be positive")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")

    validate_real_llama_fixture_pair.validate_files(
        validate_real_llama_fixture_pair.approved_fixture_root()
    )
    llama_cli = shutil.which("llama-cli")
    if llama_cli is None:
        raise FileNotFoundError("llama-cli not found on PATH")
    if not adpt_v1.llamacpp_c_api_backend_available():
        raise RuntimeError("llama.cpp C API backend is unavailable through pkg-config")

    with adpt_v1.Adapter.open(REAL_ADPT) as bridge_probe:
        bridge = bridge_probe.runtime_bridge
    if bridge is None:
        raise AssertionError("real ADPT fixture must expose runtime_bridge")
    base_model = bridge["base_model"]

    cli = run_backend(
        backend=adpt_v1.LLAMACPP_CLI_BACKEND,
        base_model=base_model,
        prompt=args.prompt,
        tokens=args.tokens,
        threads=args.threads,
        ctx_size=args.ctx_size,
        timeout=args.timeout,
    )
    c_api = run_backend(
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        base_model=base_model,
        prompt=args.prompt,
        tokens=args.tokens,
        threads=args.threads,
        ctx_size=args.ctx_size,
        timeout=args.timeout,
    )

    c_api_detail = c_api["generate"]["llama_cpp_c_api"]
    environment = cli["llama_cpp_detail"]["environment"]
    record = {
        "schema_version": 1,
        "task_id": "11.2 Flux C API Native Generate Backend",
        "created_at": dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "ok": True,
        "prompt": args.prompt,
        "prompt_hash": adpt_v1.prompt_sha256(args.prompt),
        "max_tokens": args.tokens,
        "llama_cli_path": llama_cli,
        "llama_cli_version": llama_version(llama_cli, environment),
        "base_model": {
            "path": base_model["uri"],
            "bytes": base_model["bytes"],
            "sha256": base_model["sha256"],
            "model_id": base_model["model_id"],
        },
        "adapter_package": {
            "path": str(REAL_ADPT),
            "bytes": REAL_ADPT.stat().st_size,
            "sha256": adpt_v1.sha256_file(REAL_ADPT),
            "adapter_id": cli["benchmark"]["adapter"],
        },
        "lora_adapter": {
            "path": bridge["uri"],
            "bytes": bridge["bytes"],
            "sha256": bridge["sha256"],
            "adapter_id": cli["benchmark"]["adapter"],
        },
        "backend_capabilities": {
            adpt_v1.LLAMACPP_CLI_BACKEND: {
                "open": True,
                "attach_adapter": True,
                "generate": True,
                "detach_adapter": True,
                "process_backend": True,
            },
            adpt_v1.LLAMACPP_C_API_BACKEND: {
                "open": True,
                "attach_adapter": True,
                "generate": True,
                "detach_adapter": True,
                "native_generate_enabled": c_api_detail["native_generate_enabled"],
                "fallback_backend": c_api_detail["fallback_backend"],
                "process_backend": False,
            },
        },
        "model_api": {
            adpt_v1.LLAMACPP_CLI_BACKEND: {
                "open": cli["open"],
                "attach": cli["attach"],
                "generate": cli["generate"],
                "detach": cli["detach"],
            },
            adpt_v1.LLAMACPP_C_API_BACKEND: {
                "open": c_api["open"],
                "attach": c_api["attach"],
                "generate": c_api["generate"],
                "detach": c_api["detach"],
            },
        },
        "generated_text": {
            adpt_v1.LLAMACPP_CLI_BACKEND: cli["generated_text"],
            adpt_v1.LLAMACPP_C_API_BACKEND: c_api["generated_text"],
        },
        "metrics": {
            adpt_v1.LLAMACPP_CLI_BACKEND: cli["metrics"],
            adpt_v1.LLAMACPP_C_API_BACKEND: c_api["metrics"],
        },
        "runtime_flags": {
            adpt_v1.LLAMACPP_CLI_BACKEND: runtime_flags(
                adpt_v1.LLAMACPP_CLI_BACKEND,
                cli["llama_cpp_detail"],
            ),
            adpt_v1.LLAMACPP_C_API_BACKEND: runtime_flags(
                adpt_v1.LLAMACPP_C_API_BACKEND,
                c_api["llama_cpp_detail"],
            ),
        },
        "benchmarks": {
            adpt_v1.LLAMACPP_CLI_BACKEND: cli["benchmark"],
            adpt_v1.LLAMACPP_C_API_BACKEND: c_api["benchmark"],
        },
        "detach_semantics": {
            adpt_v1.LLAMACPP_CLI_BACKEND: cli["detach"]["attached_adapters"],
            adpt_v1.LLAMACPP_C_API_BACKEND: c_api["detach"]["attached_adapters"],
            "identical_empty_state": cli["detach"]["attached_adapters"] == c_api["detach"]["attached_adapters"] == [],
        },
        "c_api_generate": c_api_detail,
        "timing_notes": (
            "11.2 keeps llama.cpp-cli as a comparison backend only. "
            "backend=llama.cpp-c-api now uses the native in-process C API "
            "generation path for Model.generate and records no CLI fallback "
            "command while preserving attach/detach state semantics."
        ),
    }
    for benchmark in record["benchmarks"].values():
        adpt_v1.validate_benchmark_v1_record(benchmark)
    if not record["detach_semantics"]["identical_empty_state"]:
        raise AssertionError("CLI and C API detach semantics must both leave an empty state")
    return record


def main() -> int:
    args = parse_args()
    record = run_comparison(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"llama.cpp C API backend comparison ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        FileNotFoundError,
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"llama.cpp C API backend comparison failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
