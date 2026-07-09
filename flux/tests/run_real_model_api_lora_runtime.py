#!/usr/bin/env python3
"""Run the Phase 9.3 real Model API smoke through llama.cpp-cli."""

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
DEFAULT_OUTPUT = ROOT / "benchmarks" / "real_model_api_lora_runtime.json"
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


def benchmark_from_runtime(
    *,
    adapter: adpt_v1.Adapter,
    lookup: adpt_v1.AdapterCacheLookup,
    prompt: str,
    load_ms: float,
    mmap_ms: float,
    attach_ms: float,
    generate_response: dict[str, Any],
    detach_ms: float,
) -> dict[str, Any]:
    cli_metrics = generate_response["llama_cpp_cli"]["metrics"]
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
        "first_token_ms": cli_metrics["first_token_ms"],
        "generate_ms": cli_metrics["generate_ms"],
        "detach_ms": round(detach_ms, 6),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": lookup.cache_hit,
        "cache_items": lookup.stats.cache_items,
        "mapped_mib": round(cli_metrics["mapped_mib"] + lookup.stats.mapped_mib, 6),
        "rss_mib": cli_metrics["rss_mib"],
        "backend": adpt_v1.LLAMACPP_CLI_BACKEND,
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


def run_smoke(args: argparse.Namespace) -> dict[str, Any]:
    if args.tokens <= 0:
        raise ValueError("--tokens must be positive")

    validate_real_llama_fixture_pair.validate_files(
        validate_real_llama_fixture_pair.approved_fixture_root()
    )
    llama_cli = shutil.which("llama-cli")
    if llama_cli is None:
        raise FileNotFoundError("llama-cli not found on PATH")

    wall_started = time.perf_counter()
    open_started = time.perf_counter()

    with adpt_v1.Adapter.open(REAL_ADPT) as bridge_probe:
        bridge = bridge_probe.runtime_bridge
    if bridge is None:
        raise AssertionError("real ADPT fixture must expose runtime_bridge")
    base_model = bridge["base_model"]

    model = adpt_v1.Model.open(
        base_model["uri"],
        base_model_id=base_model["model_id"],
        backend=adpt_v1.LLAMACPP_CLI_BACKEND,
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
            args.prompt,
            max_tokens=args.tokens,
            threads=args.threads,
            ctx_size=args.ctx_size,
            timeout=args.timeout,
        )

        detach_started = time.perf_counter()
        detach = model.detach_adapter(adapter.adapter_id)
        detach_ms = (time.perf_counter() - detach_started) * 1000.0

        wall_ms = (time.perf_counter() - wall_started) * 1000.0
        benchmark = benchmark_from_runtime(
            adapter=adapter,
            lookup=lookup,
            prompt=args.prompt,
            load_ms=model_open_ms + mmap_ms,
            mmap_ms=mmap_ms,
            attach_ms=attach_ms,
            generate_response=generate,
            detach_ms=detach_ms,
        )
        cli_detail = generate["llama_cpp_cli"]
        cli_metrics = cli_detail["metrics"]
        environment = cli_detail["environment"]
        record = {
            "schema_version": 1,
            "task_id": "9.3 Real Model API Smoke",
            "created_at": dt.datetime.now(dt.timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "ok": True,
            "backend": adpt_v1.LLAMACPP_CLI_BACKEND,
            "llama_cli_path": llama_cli,
            "llama_cli_version": llama_version(llama_cli, environment),
            "command": cli_detail["command"],
            "timed_command": cli_detail["timed_command"],
            "environment": environment,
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
                "adapter_id": adapter.adapter_id,
            },
            "lora_adapter": {
                "path": bridge["uri"],
                "bytes": bridge["bytes"],
                "sha256": bridge["sha256"],
                "adapter_id": adapter.adapter_id,
            },
            "prompt": args.prompt,
            "prompt_hash": adpt_v1.prompt_sha256(args.prompt),
            "generated_text": generate["text"],
            "model_api": {
                "open": runtime_open_record(model),
                "attach": attach,
                "generate": generate,
                "detach": detach,
            },
            "metrics": {
                "load_ms": benchmark["load_ms"],
                "model_open_ms": round(model_open_ms, 6),
                "mmap_ms": benchmark["mmap_ms"],
                "attach_ms": benchmark["attach_ms"],
                "first_token_ms": benchmark["first_token_ms"],
                "generate_ms": benchmark["generate_ms"],
                "detach_ms": benchmark["detach_ms"],
                "wall_ms": round(wall_ms, 6),
                "llama_cli_wall_ms": cli_metrics["wall_ms"],
                "rss_mib": benchmark["rss_mib"],
                "max_rss_bytes": cli_metrics["max_rss_bytes"],
                "mapped_mib": benchmark["mapped_mib"],
                "gguf_mapped_mib": cli_metrics["mapped_mib"],
                "adpt_mapped_mib": lookup.stats.mapped_mib,
                "cache_hit": lookup.cache_hit,
                "cache_items": lookup.stats.cache_items,
            },
            "benchmark": benchmark,
            "timing_notes": (
                "Model.open and AdapterCache mmap are measured separately from llama-cli. "
                "llama-cli applies --lora during process startup, so first_token_ms includes "
                "the real base GGUF load plus LoRA attach work for this process backend."
            ),
        }

    if record["model_api"]["detach"]["attached_adapters"]:
        raise AssertionError("detach must leave the model with no attached adapters")
    return record


def main() -> int:
    args = parse_args()
    record = run_smoke(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"real Model API llama.cpp-cli smoke ok: {args.output}")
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
        print(f"real Model API llama.cpp-cli smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
