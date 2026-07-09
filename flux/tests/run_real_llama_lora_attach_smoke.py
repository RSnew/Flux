#!/usr/bin/env python3
"""Run the real llama.cpp TinyLlama GGUF + GGUF LoRA attach smoke test."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "real_llama_lora_attach_smoke.json"
FIXTURE_BASE = Path("base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf")
FIXTURE_LORA = Path("lora/Bob-tinyllma-law-lora-f16.gguf")
MAX_CAPTURE_BYTES = 2 * 1024 * 1024
MIB = 1024 * 1024


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--prompt", default="Say ok.")
    parser.add_argument("--tokens", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=128)
    return parser.parse_args()


def sha256_file(path: Path) -> str:
    return validate_real_llama_fixture_pair.sha256_file(path)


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


def external_env(fixture_root: Path) -> dict[str, str]:
    model_root = fixture_root.parent
    env = dict(os.environ)
    for key, dirname in (
        ("LLAMA_CACHE", "llama-cache"),
        ("HF_HOME", "hf-home"),
        ("HF_HUB_CACHE", "hf-cache"),
    ):
        path = model_root / dirname
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    return env


def validate_external_path(path: Path) -> None:
    resolved = path.resolve()
    if str(resolved).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"model fixture path is on system disk: {resolved}")
    roots = [root.resolve() for root in validate_real_llama_fixture_pair.APPROVED_ROOTS if root.exists()]
    if not any(str(resolved).startswith(str(root) + "/") or resolved == root for root in roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {resolved}")


def decode_output(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").replace("\r", "")


def generated_text_from_output(output: str, prompt: str) -> str:
    marker = f"> {prompt}\n\n"
    start = output.find(marker)
    if start >= 0:
        tail = output[start + len(marker) :]
    else:
        prompt_at = output.find(prompt)
        tail = output[prompt_at + len(prompt) :] if prompt_at >= 0 else output

    stops = [
        "common_memory_breakdown_print:",
        "\n\n[ Prompt:",
        "\nggml_metal_free:",
        "\nExiting...",
    ]
    stop_positions = [tail.find(stop) for stop in stops if tail.find(stop) >= 0]
    if stop_positions:
        tail = tail[: min(stop_positions)]
    return tail.strip()


def parse_time_l(output: str) -> dict[str, float | int]:
    metrics: dict[str, float | int] = {}
    real_match = re.search(r"^\s*([0-9.]+)\s+real\s+([0-9.]+)\s+user\s+([0-9.]+)\s+sys", output, re.M)
    if real_match:
        metrics["real_s"] = float(real_match.group(1))
        metrics["user_s"] = float(real_match.group(2))
        metrics["sys_s"] = float(real_match.group(3))

    integer_fields = {
        "maximum resident set size": "max_rss_bytes",
        "page faults": "page_faults",
        "swaps": "swaps",
        "block input operations": "block_input_operations",
        "block output operations": "block_output_operations",
        "peak memory footprint": "peak_memory_footprint_bytes",
    }
    for label, field in integer_fields.items():
        match = re.search(rf"^\s*(\d+)\s+{re.escape(label)}", output, re.M)
        if match:
            metrics[field] = int(match.group(1))

    tps_match = re.search(r"\[\s*Prompt:\s*([0-9.]+)\s*t/s\s*\|\s*Generation:\s*([0-9.]+)\s*t/s\s*\]", output)
    if tps_match:
        metrics["prompt_tps"] = float(tps_match.group(1))
        metrics["generation_tps"] = float(tps_match.group(2))
    return metrics


def run_command(command: list[str], *, env: dict[str, str], prompt: str, timeout: float) -> tuple[int, str, float | None, float]:
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.stdout is None:
        raise RuntimeError("failed to capture llama-cli output")

    fd = process.stdout.fileno()
    os.set_blocking(fd, False)
    captured = bytearray()
    first_generation_seen_at: float | None = None
    marker = f"> {prompt}\n\n"

    while True:
        now = time.perf_counter()
        if now - started > timeout:
            process.kill()
            process.wait(timeout=5)
            raise TimeoutError(f"llama-cli smoke timed out after {timeout:.1f}s")

        ready, _, _ = select.select([fd], [], [], 0.05)
        if ready:
            while True:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                captured.extend(chunk)
                if len(captured) > MAX_CAPTURE_BYTES:
                    process.kill()
                    process.wait(timeout=5)
                    raise RuntimeError("llama-cli smoke output exceeded capture limit")
                if first_generation_seen_at is None:
                    text = decode_output(bytes(captured))
                    marker_at = text.find(marker)
                    if marker_at >= 0 and text[marker_at + len(marker) :].strip():
                        first_generation_seen_at = time.perf_counter()

        if process.poll() is not None:
            while True:
                try:
                    chunk = os.read(fd, 65536)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                captured.extend(chunk)
            break

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    first_token_ms = (
        (first_generation_seen_at - started) * 1000.0
        if first_generation_seen_at is not None
        else None
    )
    return process.returncode, decode_output(bytes(captured)), first_token_ms, elapsed_ms


def build_benchmark(
    *,
    prompt: str,
    token_count: int,
    base_path: Path,
    lora_path: Path,
    returncode: int,
    output: str,
    first_token_ms: float | None,
    elapsed_ms: float,
) -> dict[str, Any]:
    parsed = parse_time_l(output)
    wall_ms = float(parsed.get("real_s", elapsed_ms / 1000.0)) * 1000.0
    generation_tps = parsed.get("generation_tps")
    generation_ms = (
        (token_count / float(generation_tps)) * 1000.0
        if isinstance(generation_tps, float) and generation_tps > 0
        else max(0.0, wall_ms - (first_token_ms or 0.0))
    )
    if first_token_ms is None:
        first_token_ms = max(0.0, wall_ms - generation_ms)
    detach_ms = max(0.0, wall_ms - first_token_ms - generation_ms)
    max_rss_bytes = int(parsed.get("max_rss_bytes", 0))

    benchmark = {
        "adapter": "Bob-tinyllma-law-lora-f16",
        "domain": "law",
        "status": "candidate",
        "size_mib": round(lora_path.stat().st_size / MIB, 6),
        "load_ms": round(first_token_ms, 6),
        "mmap_ms": round(first_token_ms, 6),
        "prefetch_bytes": 0,
        "prefetch_ms": 0.0,
        "attach_ms": 0.0,
        "first_token_ms": round(first_token_ms, 6),
        "generate_ms": round(generation_ms, 6),
        "detach_ms": round(detach_ms, 6),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": False,
        "cache_items": 1,
        "mapped_mib": round((base_path.stat().st_size + lora_path.stat().st_size) / MIB, 6),
        "rss_mib": round(max_rss_bytes / MIB, 6) if max_rss_bytes else 0.0,
        "backend": "llama.cpp",
        "base_model_id": "tinyllama-1.1b-chat-v1.0.Q2_K",
        "prompt_hash": adpt_v1.prompt_sha256(prompt),
        "ok": returncode == 0,
    }
    return {field: benchmark[field] for field in adpt_v1.BENCHMARK_V1_FIELDS}


def main() -> int:
    args = parse_args()
    if args.tokens <= 0:
        raise ValueError("--tokens must be positive")

    fixture_root = validate_real_llama_fixture_pair.approved_fixture_root()
    validate_real_llama_fixture_pair.validate_files(fixture_root)
    base_path = fixture_root / FIXTURE_BASE
    lora_path = fixture_root / FIXTURE_LORA
    for path in (fixture_root, base_path, lora_path):
        validate_external_path(path)

    llama_cli = shutil.which("llama-cli")
    if llama_cli is None:
        raise FileNotFoundError("llama-cli not found on PATH")

    env = external_env(fixture_root)
    command = [
        "/usr/bin/time",
        "-l",
        llama_cli,
        "-m",
        str(base_path),
        "--lora",
        str(lora_path),
        "-p",
        args.prompt,
        "-n",
        str(args.tokens),
        "--no-warmup",
        "--mmap",
        "--single-turn",
        "--simple-io",
        "--no-display-prompt",
        "--seed",
        "1",
        "--temp",
        "0",
        "-t",
        str(args.threads),
        "-c",
        str(args.ctx_size),
        "--offline",
    ]

    returncode, output, first_token_ms, elapsed_ms = run_command(
        command,
        env=env,
        prompt=args.prompt,
        timeout=args.timeout,
    )
    generated = generated_text_from_output(output, args.prompt)
    benchmark = build_benchmark(
        prompt=args.prompt,
        token_count=args.tokens,
        base_path=base_path,
        lora_path=lora_path,
        returncode=returncode,
        output=output,
        first_token_ms=first_token_ms,
        elapsed_ms=elapsed_ms,
    )
    adpt_v1.validate_benchmark_v1_record(benchmark)

    parsed_metrics = parse_time_l(output)
    record = {
        "schema_version": 1,
        "task_id": "8.4 Real LoRA Attach Smoke",
        "created_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "ok": returncode == 0 and bool(generated),
        "backend": "llama.cpp",
        "llama_cli_path": llama_cli,
        "llama_cli_version": llama_version(llama_cli, env),
        "command": command,
        "environment": {
            "LLAMA_CACHE": env["LLAMA_CACHE"],
            "HF_HOME": env["HF_HOME"],
            "HF_HUB_CACHE": env["HF_HUB_CACHE"],
        },
        "base_model": {
            "path": str(base_path),
            "bytes": base_path.stat().st_size,
            "sha256": sha256_file(base_path),
            "model_id": "tinyllama-1.1b-chat-v1.0.Q2_K",
        },
        "lora_adapter": {
            "path": str(lora_path),
            "bytes": lora_path.stat().st_size,
            "sha256": sha256_file(lora_path),
            "adapter_id": "Bob-tinyllma-law-lora-f16",
        },
        "prompt": args.prompt,
        "generated_text": generated,
        "metrics": {
            "elapsed_ms": round(elapsed_ms, 6),
            "first_token_ms": benchmark["first_token_ms"],
            "wall_ms": benchmark["load_ms"] + benchmark["generate_ms"] + benchmark["detach_ms"],
            "max_rss_bytes": int(parsed_metrics.get("max_rss_bytes", 0)),
            "max_rss_mib": benchmark["rss_mib"],
            "prompt_tps": parsed_metrics.get("prompt_tps"),
            "generation_tps": parsed_metrics.get("generation_tps"),
            "page_faults": parsed_metrics.get("page_faults"),
            "swaps": parsed_metrics.get("swaps"),
            "block_input_operations": parsed_metrics.get("block_input_operations"),
            "block_output_operations": parsed_metrics.get("block_output_operations"),
            "peak_memory_footprint_bytes": parsed_metrics.get("peak_memory_footprint_bytes"),
        },
        "benchmark": benchmark,
        "timing_notes": (
            "llama-cli applies --lora during model load; this CLI version does not expose "
            "a separate LoRA attach duration, so attach_ms is 0.0 and load_ms includes attach."
        ),
        "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
        "output_excerpt": output[-2000:],
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8")
    if not record["ok"]:
        print(f"real llama LoRA attach smoke failed; wrote {args.output}", file=sys.stderr)
        return 1
    print(f"real llama LoRA attach smoke ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, FileNotFoundError, OSError, RuntimeError, TimeoutError, ValueError, subprocess.SubprocessError) as exc:
        print(f"real llama LoRA attach smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
