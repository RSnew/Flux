#!/usr/bin/env python3
"""Run the Phase 11.1 in-process llama.cpp C API generate smoke."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_c_api_generate_smoke.c"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "inprocess_c_api_generate_smoke.json"
BUILD_DIR_ENV = "LLAMACPP_C_API_GENERATE_SMOKE_BUILD_DIR"
BIN_NAME = "llamacpp_c_api_generate_smoke"
DEFAULT_PROMPT = "Name one legal term:"

REAL_ADPT = lora_runner.REAL_ADPT
BASE_MODEL_ID = lora_runner.BASE_MODEL_ID
BASE_EXPECTED_BYTES = lora_runner.BASE_EXPECTED_BYTES
BASE_EXPECTED_SHA256 = lora_runner.BASE_EXPECTED_SHA256
LORA_ADAPTER_ID = lora_runner.LORA_ADAPTER_ID
LORA_EXPECTED_BYTES = lora_runner.LORA_EXPECTED_BYTES
LORA_EXPECTED_SHA256 = lora_runner.LORA_EXPECTED_SHA256


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--tokens", type=int, default=4)
    parser.add_argument("--ctx-size", type=int, default=256)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=180.0)
    return parser.parse_args()


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def resolve_build_dir() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    override = os.environ.get(BUILD_DIR_ENV)
    if override:
        build_dir = Path(override).expanduser()
        if not build_dir.is_absolute():
            build_dir = (ROOT / build_dir).resolve()
        return build_dir, None
    temp_build_dir = tempfile.TemporaryDirectory(prefix="flux-llamacpp-c-api-generate-")
    return Path(temp_build_dir.name), temp_build_dir


def compile_smoke(*, flags: str, build_dir: Path) -> Path:
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = build_dir / BIN_NAME
    cmd = [
        os.environ.get("CC", "cc"),
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        str(SOURCE),
        *shlex.split(flags),
        "-o",
        str(binary),
    ]
    subprocess.check_call(cmd, cwd=ROOT)
    return binary


def smoke_env(llama_prefix: str, ggml_prefix: str) -> dict[str, str]:
    env = os.environ.copy()
    lib_dirs = [str(Path(llama_prefix) / "lib"), str(Path(ggml_prefix) / "lib")]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return env


def run_smoke(
    *,
    binary: Path,
    base_path: Path,
    lora_path: Path,
    prompt: str,
    tokens: int,
    ctx_size: int,
    threads: int,
    scale: float,
    timeout: float,
    env: dict[str, str],
) -> tuple[list[str], str, str]:
    command = [
        str(binary),
        str(base_path),
        str(lora_path),
        prompt,
        str(tokens),
        str(ctx_size),
        str(threads),
        f"{scale:.6f}",
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            "in-process C API generate smoke failed with "
            f"exit {completed.returncode}; stdout={completed.stdout[-3000:]!r}; "
            f"stderr={completed.stderr[-3000:]!r}"
        )
    return command, completed.stdout, completed.stderr


def parse_smoke_output(output: str) -> dict[str, str]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0] != "llamacpp_c_api_generate_smoke ok":
        raise AssertionError(f"unexpected C API generate smoke header: {output[-3000:]}")
    parsed: dict[str, str] = {}
    for line in lines[1:]:
        if "=" not in line:
            raise AssertionError(f"unexpected C API generate smoke line: {line}")
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def require_int(parsed: dict[str, str], key: str) -> int:
    value = parsed.get(key)
    if value is None:
        raise AssertionError(f"C API generate smoke output missing {key}")
    return int(value)


def require_float(parsed: dict[str, str], key: str) -> float:
    value = parsed.get(key)
    if value is None:
        raise AssertionError(f"C API generate smoke output missing {key}")
    return float(value)


def require_bool(parsed: dict[str, str], key: str) -> bool:
    return require_int(parsed, key) == 1


def us_to_ms(value_us: int) -> float:
    return round(value_us / 1000.0, 6)


def text_from_hex(value: str) -> str:
    if not value:
        return ""
    return bytes.fromhex(value).decode("utf-8", errors="replace")


def token_ids(value: str) -> list[int]:
    if not value:
        return []
    return [int(item) for item in value.split(",") if item]


def peak_rss_bytes(parsed: dict[str, str]) -> int:
    rss_keys = (
        "max_rss_bytes",
        "rss_after_model_load_bytes",
        "rss_after_context_init_bytes",
        "rss_after_lora_load_bytes",
        "rss_after_lora_attach_bytes",
        "rss_after_prompt_decode_bytes",
        "rss_after_generate_bytes",
        "rss_after_lora_detach_bytes",
    )
    return max(require_int(parsed, key) for key in rss_keys)


def build_benchmark(
    *,
    adapter: adpt_v1.Adapter,
    base_path: Path,
    lora_path: Path,
    prompt: str,
    parsed: dict[str, str],
) -> dict[str, Any]:
    model_load_ms = us_to_ms(require_int(parsed, "model_load_us"))
    lora_load_ms = us_to_ms(require_int(parsed, "lora_load_us"))
    load_ms = round(model_load_ms + lora_load_ms, 6)
    fields = {
        "adapter": adapter.adapter_id,
        "domain": adapter.domain,
        "status": adapter.status,
        "size_mib": adpt_v1.bytes_to_mib(lora_path.stat().st_size),
        "load_ms": load_ms,
        "mmap_ms": load_ms,
        "prefetch_bytes": 0,
        "prefetch_ms": 0.0,
        "attach_ms": us_to_ms(require_int(parsed, "lora_attach_us")),
        "first_token_ms": us_to_ms(require_int(parsed, "first_token_us")),
        "generate_ms": us_to_ms(require_int(parsed, "generate_us")),
        "detach_ms": us_to_ms(require_int(parsed, "lora_detach_us")),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": False,
        "cache_items": 1,
        "mapped_mib": adpt_v1.bytes_to_mib(base_path.stat().st_size + lora_path.stat().st_size),
        "rss_mib": adpt_v1.bytes_to_mib(peak_rss_bytes(parsed)),
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "base_model_id": BASE_MODEL_ID,
        "prompt_hash": adpt_v1.prompt_sha256(prompt),
        "ok": True,
    }
    benchmark = {field: fields[field] for field in adpt_v1.BENCHMARK_V1_FIELDS}
    adpt_v1.validate_benchmark_v1_record(benchmark)
    return benchmark


def build_record(
    *,
    adapter: adpt_v1.Adapter,
    bridge: dict[str, Any],
    base_path: Path,
    lora_path: Path,
    prompt: str,
    command: list[str],
    stdout: str,
    stderr: str,
    parsed: dict[str, str],
    llama_version: str,
    ggml_version: str,
    flags: str,
    llama_prefix: str,
    ggml_prefix: str,
) -> dict[str, Any]:
    benchmark = build_benchmark(
        adapter=adapter,
        base_path=base_path,
        lora_path=lora_path,
        prompt=prompt,
        parsed=parsed,
    )
    generated_text = text_from_hex(parsed["generated_text_hex"])
    generated_ids = token_ids(parsed["generated_token_ids"])
    free_ms = us_to_ms(
        require_int(parsed, "sampler_free_us")
        + require_int(parsed, "prompt_batch_free_us")
        + require_int(parsed, "generation_batch_free_us")
        + require_int(parsed, "lora_free_us")
        + require_int(parsed, "context_free_us")
        + require_int(parsed, "model_free_us")
        + require_int(parsed, "backend_free_us")
    )
    timing = {
        "ggml_backend_load_all_ms": us_to_ms(require_int(parsed, "ggml_backend_load_all_us")),
        "backend_init_ms": us_to_ms(require_int(parsed, "backend_init_us")),
        "load_ms": benchmark["load_ms"],
        "model_load_ms": us_to_ms(require_int(parsed, "model_load_us")),
        "mmap_ms": benchmark["mmap_ms"],
        "context_create_ms": us_to_ms(require_int(parsed, "context_init_us")),
        "lora_load_ms": us_to_ms(require_int(parsed, "lora_load_us")),
        "attach_ms": benchmark["attach_ms"],
        "tokenize_ms": us_to_ms(require_int(parsed, "tokenize_us")),
        "sampler_init_ms": us_to_ms(require_int(parsed, "sampler_init_us")),
        "prompt_decode_ms": us_to_ms(require_int(parsed, "prompt_decode_us")),
        "sampling_ms": us_to_ms(require_int(parsed, "sampling_us")),
        "generated_decode_ms": us_to_ms(require_int(parsed, "generated_decode_us")),
        "first_token_ms": benchmark["first_token_ms"],
        "generate_ms": benchmark["generate_ms"],
        "detach_ms": benchmark["detach_ms"],
        "sampler_free_ms": us_to_ms(require_int(parsed, "sampler_free_us")),
        "prompt_batch_free_ms": us_to_ms(require_int(parsed, "prompt_batch_free_us")),
        "generation_batch_free_ms": us_to_ms(require_int(parsed, "generation_batch_free_us")),
        "lora_free_ms": us_to_ms(require_int(parsed, "lora_free_us")),
        "context_free_ms": us_to_ms(require_int(parsed, "context_free_us")),
        "model_free_ms": us_to_ms(require_int(parsed, "model_free_us")),
        "backend_free_ms": us_to_ms(require_int(parsed, "backend_free_us")),
        "free_ms": free_ms,
        "total_ms": us_to_ms(require_int(parsed, "total_us")),
    }
    rss_fields = {
        "rss_before_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_before_bytes")),
        "rss_after_backend_init_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_backend_init_bytes")),
        "rss_after_model_load_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_model_load_bytes")),
        "rss_after_context_init_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_context_init_bytes")),
        "rss_after_lora_load_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_load_bytes")),
        "rss_after_lora_attach_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_attach_bytes")),
        "rss_after_prompt_decode_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_prompt_decode_bytes")),
        "rss_after_generate_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_generate_bytes")),
        "rss_after_sampler_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_sampler_free_bytes")),
        "rss_after_batches_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_batches_free_bytes")),
        "rss_after_lora_detach_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_detach_bytes")),
        "rss_after_lora_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_free_bytes")),
        "rss_after_context_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_context_free_bytes")),
        "rss_after_model_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_model_free_bytes")),
        "rss_after_backend_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_backend_free_bytes")),
        "max_rss_mib": benchmark["rss_mib"],
        "max_rss_bytes": peak_rss_bytes(parsed),
    }
    cleanup_order = parsed["cleanup_order"].split(",")
    metrics = {
        **timing,
        **rss_fields,
        "mapped_bytes": base_path.stat().st_size + lora_path.stat().st_size,
        "mapped_mib": benchmark["mapped_mib"],
        "rss_mib": benchmark["rss_mib"],
    }
    native_generate = {
        "native_generate_enabled": True,
        "attach_detach_capable": True,
        "fallback_backend": None,
        "fallback_reason": None,
        "tokenizer": "llama_tokenize",
        "prompt_decode": "llama_decode",
        "sampler": "llama_sampler_init_greedy",
        "generated_token_decode": "llama_decode",
        "generated_tokens": require_int(parsed, "tokens_generated"),
        "generated_decode_count": require_int(parsed, "generated_decode_count"),
        "generated_token_ids": generated_ids,
        "generated_text": generated_text,
        "generated_text_hex": parsed["generated_text_hex"],
        "generated_text_sha256": hashlib.sha256(bytes.fromhex(parsed["generated_text_hex"])).hexdigest(),
        "generated_text_preview": parsed["generated_text_preview"],
        "generated_text_truncated": require_bool(parsed, "generated_text_truncated"),
        "stopped_on_eog": require_bool(parsed, "stopped_on_eog"),
        "first_token_ms": benchmark["first_token_ms"],
        "generate_ms": benchmark["generate_ms"],
    }
    return {
        "schema_version": 1,
        "task_id": "11.1 In-Process C API Generate Smoke",
        "created_at": dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "ok": True,
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "operation": "native_generate",
        "native_generate_enabled": True,
        "fallback_backend": None,
        "base_model": {
            "path": str(base_path),
            "bytes": base_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(base_path),
            "model_id": BASE_MODEL_ID,
        },
        "lora_adapter": {
            "path": str(lora_path),
            "bytes": lora_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(lora_path),
            "adapter_id": adapter.adapter_id,
            "scale": require_float(parsed, "requested_scale"),
        },
        "adapter_package": {
            "path": str(adapter.path),
            "bytes": adapter.path.stat().st_size,
            "sha256": adpt_v1.sha256_file(adapter.path),
            "adapter_id": adapter.adapter_id,
            "runtime_bridge": bridge,
        },
        "mmap": {
            "use_mmap": require_bool(parsed, "model_use_mmap"),
            "use_mlock": require_bool(parsed, "model_use_mlock"),
            "n_gpu_layers": require_int(parsed, "model_n_gpu_layers"),
        },
        "context": {
            "requested_n_ctx": require_int(parsed, "requested_n_ctx"),
            "actual_n_ctx": require_int(parsed, "actual_n_ctx"),
            "requested_n_threads": require_int(parsed, "requested_n_threads"),
            "actual_n_threads": require_int(parsed, "actual_n_threads"),
        },
        "prompt": {
            "text": prompt,
            "prompt_hash": adpt_v1.prompt_sha256(prompt),
            "tokenized": require_bool(parsed, "prompt_tokenized"),
            "decoded": require_bool(parsed, "prompt_decoded"),
            "prompt_token_count": require_int(parsed, "prompt_token_count"),
            "prompt_token_capacity": require_int(parsed, "prompt_token_capacity"),
        },
        "generation": native_generate,
        "lifecycle": {
            "backend_initialized": require_bool(parsed, "backend_initialized"),
            "model_loaded": require_bool(parsed, "model_loaded"),
            "context_created": require_bool(parsed, "context_created"),
            "lora_loaded": require_bool(parsed, "lora_loaded"),
            "lora_attach_succeeded": require_bool(parsed, "lora_attach_succeeded"),
            "sampler_created": require_bool(parsed, "sampler_created"),
            "prompt_batch_freed": require_bool(parsed, "prompt_batch_freed"),
            "generation_batch_freed": require_bool(parsed, "generation_batch_freed"),
            "sampler_freed": require_bool(parsed, "sampler_freed"),
            "lora_detach_attempted": require_bool(parsed, "lora_detach_attempted"),
            "lora_detached": require_bool(parsed, "lora_detached"),
            "lora_freed": require_bool(parsed, "lora_freed"),
            "context_freed": require_bool(parsed, "context_freed"),
            "model_freed": require_bool(parsed, "model_freed"),
            "backend_freed": require_bool(parsed, "backend_freed"),
            "attach_result": require_int(parsed, "attach_result"),
            "detach_result": require_int(parsed, "detach_result"),
            "prompt_decode_result": require_int(parsed, "prompt_decode_result"),
            "last_decode_result": require_int(parsed, "last_decode_result"),
            "active_lora_count_after_detach": require_int(parsed, "active_lora_count_after_detach"),
            "tokens_generated": require_int(parsed, "tokens_generated"),
            "cleanup_order": cleanup_order,
        },
        "model_metadata": {
            "llama_model_size_bytes": require_int(parsed, "model_size_bytes"),
            "llama_model_n_params": require_int(parsed, "model_n_params"),
            "llama_model_n_layer": require_int(parsed, "model_n_layer"),
            "llama_model_desc": parsed.get("model_desc", ""),
            "vocab_n_tokens": require_int(parsed, "vocab_n_tokens"),
        },
        "runtime_support": {
            "supports_mmap": require_bool(parsed, "supports_mmap"),
            "supports_mlock": require_bool(parsed, "supports_mlock"),
            "supports_gpu_offload": require_bool(parsed, "supports_gpu_offload"),
            "llama_max_devices": require_int(parsed, "llama_max_devices"),
        },
        "build_metadata": {
            "source": "flux/runtime/llamacpp_c_api_generate_smoke.c",
            "cc": os.environ.get("CC", "cc"),
            "c_standard": "c11",
            "pkg_config_modules": "llama ggml",
            "pkg_config_cflags_libs": flags,
            "llama_pkg_config_version": llama_version,
            "ggml_pkg_config_version": ggml_version,
            "llama_prefix": llama_prefix,
            "ggml_prefix": ggml_prefix,
            "llama_header": str(Path(llama_prefix) / "include" / "llama.h"),
            "ggml_header": str(Path(ggml_prefix) / "include" / "ggml.h"),
            "libllama": str(Path(llama_prefix) / "lib" / "libllama.dylib"),
            "libggml": str(Path(ggml_prefix) / "lib" / "libggml.dylib"),
        },
        "command": command,
        "timing": timing,
        "metrics": metrics,
        "benchmark": benchmark,
        "benchmark_extensions": {
            "native_generate_enabled": True,
            "fallback_backend": None,
            "generated_tokens": require_int(parsed, "tokens_generated"),
            "first_token_ms": benchmark["first_token_ms"],
            "generate_ms": benchmark["generate_ms"],
            "mmap": {
                "use_mmap": require_bool(parsed, "model_use_mmap"),
                "use_mlock": require_bool(parsed, "model_use_mlock"),
                "n_gpu_layers": require_int(parsed, "model_n_gpu_layers"),
            },
            "cleanup_order": cleanup_order,
        },
        "timing_notes": (
            "11.1 runs tokenization, prompt decode, greedy sampling, generated token "
            "decode, LoRA detach, and native handle cleanup inside one C process. "
            "No external generator process is invoked."
        ),
        "stdout": stdout,
        "stderr_excerpt": stderr[-2000:],
    }


def main() -> int:
    args = parse_args()
    if not args.prompt:
        raise ValueError("--prompt must be non-empty")
    if args.tokens <= 0 or args.tokens > 8:
        raise ValueError("--tokens must be between 1 and 8")
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.scale <= 0:
        raise ValueError("--scale must be positive")

    adapter, bridge, base_path, lora_path = lora_runner.approved_fixture_pair()
    build_dir, temp_build_dir = resolve_build_dir()
    llama_version = check_output(["pkg-config", "--modversion", "llama"])
    ggml_version = check_output(["pkg-config", "--modversion", "ggml"])
    flags = check_output(["pkg-config", "--cflags", "--libs", "llama", "ggml"])
    llama_prefix = check_output(["pkg-config", "--variable=prefix", "llama"])
    ggml_prefix = check_output(["pkg-config", "--variable=prefix", "ggml"])

    try:
        binary = compile_smoke(flags=flags, build_dir=build_dir)
        command, stdout, stderr = run_smoke(
            binary=binary,
            base_path=base_path,
            lora_path=lora_path,
            prompt=args.prompt,
            tokens=args.tokens,
            ctx_size=args.ctx_size,
            threads=args.threads,
            scale=args.scale,
            timeout=args.timeout,
            env=smoke_env(llama_prefix, ggml_prefix),
        )
        parsed = parse_smoke_output(stdout)
        record = build_record(
            adapter=adapter,
            bridge=bridge,
            base_path=base_path,
            lora_path=lora_path,
            prompt=args.prompt,
            command=command,
            stdout=stdout,
            stderr=stderr,
            parsed=parsed,
            llama_version=llama_version,
            ggml_version=ggml_version,
            flags=flags,
            llama_prefix=llama_prefix,
            ggml_prefix=ggml_prefix,
        )
    finally:
        adapter.close()
        if temp_build_dir is not None:
            temp_build_dir.cleanup()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"in-process C API generate smoke ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"in-process C API generate smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
