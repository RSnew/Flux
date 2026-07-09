#!/usr/bin/env python3
"""Run the Phase 10.4 in-process llama.cpp LoRA attach smoke."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_lora_attach_smoke.c"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "inprocess_lora_attach_smoke.json"
BUILD_DIR_ENV = "LLAMACPP_LORA_ATTACH_SMOKE_BUILD_DIR"
BIN_NAME = "llamacpp_lora_attach_smoke"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)

BASE_MODEL_ID = "tinyllama-1.1b-chat-v1.0.Q2_K"
BASE_EXPECTED_BYTES = 483_116_416
BASE_EXPECTED_SHA256 = "030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa"
LORA_ADAPTER_ID = "law_tinyllama_real_lora_v1"
LORA_EXPECTED_BYTES = 9_023_744
LORA_EXPECTED_SHA256 = "687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc"
PROMPT_HASH_MARKER = "10.4 in-process LoRA attach smoke: no prompt"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--ctx-size", type=int, default=128)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--scale", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=90.0)
    return parser.parse_args()


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_approved_model_path(path: Path) -> None:
    resolved = path.resolve()
    if str(resolved).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"model fixture path is on system data volume: {resolved}")
    approved_roots = [root.resolve() for root in adpt_v1.APPROVED_MODEL_FIXTURE_ROOTS if root.exists()]
    if not any(path_is_within(resolved, root) or resolved == root for root in approved_roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {resolved}")


def bridge_path(uri: str, *, label: str) -> Path:
    path = adpt_v1.runtime_bridge_uri_to_path(uri)
    if path is None:
        raise AssertionError(f"{label} URI is not a local file path: {uri}")
    resolved = path.expanduser().resolve(strict=True)
    validate_approved_model_path(resolved)
    return resolved


def verify_file(path: Path, *, label: str, expected_bytes: int, expected_sha256: str) -> None:
    if path.stat().st_size != expected_bytes:
        raise AssertionError(f"{label} byte count mismatch: {path.stat().st_size} != {expected_bytes}")
    digest = adpt_v1.sha256_file(path)
    if digest != expected_sha256:
        raise AssertionError(f"{label} sha256 mismatch: {digest} != {expected_sha256}")


def approved_fixture_pair() -> tuple[adpt_v1.Adapter, dict[str, Any], Path, Path]:
    adapter = adpt_v1.Adapter.open(REAL_ADPT)
    try:
        if adapter.adapter_id != LORA_ADAPTER_ID:
            raise AssertionError(f"unexpected real ADPT adapter id: {adapter.adapter_id}")
        if adapter.domain != "law" or adapter.status != "candidate":
            raise AssertionError(f"unexpected real ADPT domain/status: {adapter.domain}/{adapter.status}")
        if adapter.base_model_id != BASE_MODEL_ID:
            raise AssertionError(f"unexpected real ADPT base id: {adapter.base_model_id}")
        if adapter.runtime_bridge is None:
            raise AssertionError("real ADPT fixture must expose runtime_bridge")
        bridge = adapter.runtime_bridge
        base_model = bridge.get("base_model")
        if not isinstance(base_model, dict):
            raise AssertionError("real ADPT runtime_bridge must include base_model")
        if base_model["model_id"] != BASE_MODEL_ID:
            raise AssertionError(f"runtime_bridge base model id mismatch: {base_model['model_id']}")

        base_path = bridge_path(base_model["uri"], label="base GGUF")
        lora_path = bridge_path(bridge["uri"], label="LoRA GGUF")
        verify_file(
            base_path,
            label="base GGUF",
            expected_bytes=BASE_EXPECTED_BYTES,
            expected_sha256=BASE_EXPECTED_SHA256,
        )
        verify_file(
            lora_path,
            label="LoRA GGUF",
            expected_bytes=LORA_EXPECTED_BYTES,
            expected_sha256=LORA_EXPECTED_SHA256,
        )
        if base_model["bytes"] != BASE_EXPECTED_BYTES or base_model["sha256"] != BASE_EXPECTED_SHA256:
            raise AssertionError("runtime_bridge base bytes/sha256 drifted")
        if bridge["bytes"] != LORA_EXPECTED_BYTES or bridge["sha256"] != LORA_EXPECTED_SHA256:
            raise AssertionError("runtime_bridge LoRA bytes/sha256 drifted")
        return adapter, bridge, base_path, lora_path
    except Exception:
        adapter.close()
        raise


def resolve_build_dir() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    override = os.environ.get(BUILD_DIR_ENV)
    if override:
        build_dir = Path(override).expanduser()
        if not build_dir.is_absolute():
            build_dir = (ROOT / build_dir).resolve()
        return build_dir, None
    temp_build_dir = tempfile.TemporaryDirectory(prefix="flux-llamacpp-lora-attach-")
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
            "in-process LoRA attach smoke failed with "
            f"exit {completed.returncode}; stdout={completed.stdout[-2000:]!r}; "
            f"stderr={completed.stderr[-2000:]!r}"
        )
    return command, completed.stdout, completed.stderr


def parse_smoke_output(output: str) -> dict[str, str]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0] != "llamacpp_lora_attach_smoke ok":
        raise AssertionError(f"unexpected LoRA attach smoke header: {output[-2000:]}")
    parsed: dict[str, str] = {}
    for line in lines[1:]:
        if "=" not in line:
            raise AssertionError(f"unexpected LoRA attach smoke line: {line}")
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def require_int(parsed: dict[str, str], key: str) -> int:
    value = parsed.get(key)
    if value is None:
        raise AssertionError(f"LoRA attach smoke output missing {key}")
    return int(value)


def require_float(parsed: dict[str, str], key: str) -> float:
    value = parsed.get(key)
    if value is None:
        raise AssertionError(f"LoRA attach smoke output missing {key}")
    return float(value)


def us_to_ms(value_us: int) -> float:
    return round(value_us / 1000.0, 6)


def peak_rss_bytes(parsed: dict[str, str]) -> int:
    rss_keys = (
        "max_rss_bytes",
        "rss_after_model_load_bytes",
        "rss_after_context_init_bytes",
        "rss_after_lora_load_bytes",
        "rss_after_lora_attach_bytes",
        "rss_after_lora_detach_bytes",
    )
    return max(require_int(parsed, key) for key in rss_keys)


def build_benchmark(*, adapter: adpt_v1.Adapter, base_path: Path, lora_path: Path, parsed: dict[str, str]) -> dict[str, Any]:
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
        "first_token_ms": 0.0,
        "generate_ms": 0.0,
        "detach_ms": us_to_ms(require_int(parsed, "lora_detach_us")),
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "cache_hit": False,
        "cache_items": 1,
        "mapped_mib": adpt_v1.bytes_to_mib(base_path.stat().st_size + lora_path.stat().st_size),
        "rss_mib": adpt_v1.bytes_to_mib(peak_rss_bytes(parsed)),
        "backend": "llama.cpp-c-api",
        "base_model_id": BASE_MODEL_ID,
        "prompt_hash": adpt_v1.prompt_sha256(PROMPT_HASH_MARKER),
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
    benchmark = build_benchmark(adapter=adapter, base_path=base_path, lora_path=lora_path, parsed=parsed)
    free_ms = us_to_ms(
        require_int(parsed, "lora_free_us")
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
        "detach_ms": benchmark["detach_ms"],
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
        "rss_after_lora_detach_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_detach_bytes")),
        "rss_after_lora_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_lora_free_bytes")),
        "rss_after_context_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_context_free_bytes")),
        "rss_after_model_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_model_free_bytes")),
        "rss_after_backend_free_mib": adpt_v1.bytes_to_mib(require_int(parsed, "rss_after_backend_free_bytes")),
        "max_rss_mib": benchmark["rss_mib"],
        "max_rss_bytes": peak_rss_bytes(parsed),
    }
    return {
        "schema_version": 1,
        "task_id": "10.4 In-Process LoRA Attach Smoke",
        "created_at": dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "ok": True,
        "backend": "llama.cpp-c-api",
        "operation": "lora_attach_detach",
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
            "use_mmap": parsed["model_use_mmap"] == "1",
            "use_mlock": parsed["model_use_mlock"] == "1",
            "n_gpu_layers": require_int(parsed, "model_n_gpu_layers"),
        },
        "context": {
            "requested_n_ctx": require_int(parsed, "requested_n_ctx"),
            "actual_n_ctx": require_int(parsed, "actual_n_ctx"),
            "requested_n_threads": require_int(parsed, "requested_n_threads"),
            "actual_n_threads": require_int(parsed, "actual_n_threads"),
        },
        "lifecycle": {
            "backend_initialized": parsed["backend_initialized"] == "1",
            "model_loaded": parsed["model_loaded"] == "1",
            "context_created": parsed["context_created"] == "1",
            "lora_loaded": parsed["lora_loaded"] == "1",
            "lora_attach_succeeded": parsed["lora_attach_succeeded"] == "1",
            "lora_detach_attempted": parsed["lora_detach_attempted"] == "1",
            "lora_detached": parsed["lora_detached"] == "1",
            "lora_freed": parsed["lora_freed"] == "1",
            "context_freed": parsed["context_freed"] == "1",
            "model_freed": parsed["model_freed"] == "1",
            "backend_freed": parsed["backend_freed"] == "1",
            "attach_result": require_int(parsed, "attach_result"),
            "detach_result": require_int(parsed, "detach_result"),
            "active_lora_count_after_detach": require_int(parsed, "active_lora_count_after_detach"),
            "tokens_generated": require_int(parsed, "tokens_generated"),
            "cleanup_order": parsed["cleanup_order"].split(","),
        },
        "model_metadata": {
            "llama_model_size_bytes": require_int(parsed, "model_size_bytes"),
            "llama_model_n_params": require_int(parsed, "model_n_params"),
            "llama_model_n_layer": require_int(parsed, "model_n_layer"),
            "llama_model_desc": parsed.get("model_desc", ""),
        },
        "runtime_support": {
            "supports_mmap": parsed["supports_mmap"] == "1",
            "supports_mlock": parsed["supports_mlock"] == "1",
            "supports_gpu_offload": parsed["supports_gpu_offload"] == "1",
            "llama_max_devices": require_int(parsed, "llama_max_devices"),
        },
        "build_metadata": {
            "source": "flux/runtime/llamacpp_lora_attach_smoke.c",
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
        "metrics": {
            **timing,
            **rss_fields,
            "mapped_bytes": base_path.stat().st_size + lora_path.stat().st_size,
            "mapped_mib": benchmark["mapped_mib"],
            "rss_mib": benchmark["rss_mib"],
        },
        "benchmark": benchmark,
        "generation": {
            "loaded_lora": True,
            "attached_then_detached": True,
            "generated_tokens": 0,
            "prompt_hash_marker": PROMPT_HASH_MARKER,
        },
        "timing_notes": (
            "10.4 loads the TinyLlama base GGUF with llama_model_load_from_file "
            "using use_mmap=true and use_mlock=false, creates a context, loads the "
            "Law LoRA GGUF with llama_adapter_lora_init, attaches it with "
            "llama_set_adapters_lora(ctx, adapters, 1, scales), clears it with "
            "llama_set_adapters_lora(ctx, NULL, 0, NULL), then frees "
            "adapter/context/model/backend. No token generation is required."
        ),
        "stdout": stdout,
        "stderr_excerpt": stderr[-2000:],
    }


def main() -> int:
    args = parse_args()
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.scale <= 0:
        raise ValueError("--scale must be positive")

    adapter, bridge, base_path, lora_path = approved_fixture_pair()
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
    print(f"in-process LoRA attach smoke ok: {args.output}")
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
        print(f"in-process LoRA attach smoke failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
