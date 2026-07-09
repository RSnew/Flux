#!/usr/bin/env python3
"""Validate the Phase 10.3 in-process llama.cpp base open smoke."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_inprocess_base_open_smoke as runner


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_base_open_smoke.c"
CMAKE = ROOT / "flux" / "CMakeLists.txt"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
BENCHMARK = ROOT / "benchmarks" / "inprocess_base_model_open_smoke.json"


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing in-process base open benchmark: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("in-process base open benchmark must be a JSON object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def require_numeric(value: dict[str, Any], field: str, *, positive: bool = False) -> None:
    item = value.get(field)
    if not isinstance(item, (int, float)) or isinstance(item, bool):
        raise AssertionError(f"{field} must be numeric: {item!r}")
    if positive and item <= 0:
        raise AssertionError(f"{field} must be positive: {item!r}")
    if not positive and item < 0:
        raise AssertionError(f"{field} must be non-negative: {item!r}")


def assert_close(actual: float, expected: float, label: str, tolerance: float = 0.000001) -> None:
    if abs(float(actual) - float(expected)) > tolerance:
        raise AssertionError(f"{label} mismatch: {actual} != {expected}")


def validate_source() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    required = (
        "#include <llama.h>",
        "#include <ggml.h>",
        "#include <ggml-backend.h>",
        "ggml_backend_load_all();",
        "ggml_backend_load_all_us",
        "llama_backend_init();",
        "llama_model_default_params()",
        "model_params.use_mmap = true;",
        "model_params.use_mlock = false;",
        "llama_model_load_from_file(model_path, model_params)",
        "llama_context_default_params()",
        "llama_init_from_model(model, context_params)",
        "llama_free(ctx);",
        "llama_model_free(model);",
        "llama_backend_free();",
        "lora_loaded=0",
        "tokens_generated=0",
        "cleanup_order=llama_free,llama_model_free,llama_backend_free",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"base open C source missing required text: {missing}")

    forbidden = (
        "llama_adapter_lora_init",
        "llama_set_adapters_lora",
        "llama_decode",
        "llama_sampler_",
        "llama_tokenize",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"10.3 base open smoke must not attach LoRA or generate tokens: {present}")

    cleanup_start = text.find("cleanup:")
    if cleanup_start < 0:
        raise AssertionError("base open C source missing cleanup label")
    cleanup_text = text[cleanup_start:]
    order = ("llama_free(ctx);", "llama_model_free(model);", "llama_backend_free();")
    positions = [cleanup_text.find(item) for item in order]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise AssertionError("base open C source cleanup order is missing or out of order")


def validate_runner_source() -> None:
    text = (ROOT / "flux" / "tests" / "run_llamacpp_inprocess_base_open_smoke.py").read_text(
        encoding="utf-8"
    )
    required = (
        "10.3 In-Process Base Model Open Smoke",
        "llamacpp_base_open_smoke.c",
        "APPROVED_MODEL_FIXTURE_ROOTS",
        runner.BASE_EXPECTED_SHA256,
        "TemporaryDirectory",
        "LLAMACPP_BASE_OPEN_SMOKE_BUILD_DIR",
        "use_mmap=true",
        "use_mlock=false",
        "without LoRA attach",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"base open runner missing required text: {missing}")
    if "Bob-tinyllma-law-lora-f16.gguf" in text or "llama_adapter_lora_init" in text:
        raise AssertionError("10.3 runner must not reference or load the Law LoRA fixture")


def validate_cmake_target() -> None:
    text = CMAKE.read_text(encoding="utf-8")
    required = (
        "add_executable(llamacpp_base_open_smoke EXCLUDE_FROM_ALL",
        "runtime/llamacpp_base_open_smoke.c",
        "target_link_libraries(llamacpp_base_open_smoke PRIVATE",
        "LLAMACPP_NATIVE_SHIM_INCLUDE_DIRS",
        "LLAMACPP_NATIVE_SHIM_LIBRARIES",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"CMake base open smoke target missing required text: {missing}")


def validate_gate_entry() -> None:
    gate_text = GATE.read_text(encoding="utf-8")
    validator_text = REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8")
    required = "validate_llamacpp_inprocess_base_open_smoke.py"
    if required not in gate_text:
        raise AssertionError("regression gate script missing 10.3 validator")
    if required not in validator_text:
        raise AssertionError("regression gate validator missing 10.3 validator")


def validate_approved_base_record(base_model: Any) -> Path:
    if not isinstance(base_model, dict):
        raise AssertionError("base_model must be an object")
    require_fields(base_model, ("path", "bytes", "sha256", "model_id"), "base_model")
    base_path = Path(base_model["path"]).resolve()
    expected_path = runner.approved_base_path().resolve()
    if base_path != expected_path:
        raise AssertionError(f"base path mismatch: {base_path} != {expected_path}")
    runner.validate_approved_model_path(base_path)
    if base_model["bytes"] != runner.BASE_EXPECTED_BYTES:
        raise AssertionError(f"base byte count mismatch: {base_model['bytes']}")
    if base_path.stat().st_size != runner.BASE_EXPECTED_BYTES:
        raise AssertionError("base stat size drifted")
    digest = adpt_v1.sha256_file(base_path)
    if base_model["sha256"] != digest or digest != runner.BASE_EXPECTED_SHA256:
        raise AssertionError(f"base sha256 mismatch: payload={base_model['sha256']} actual={digest}")
    if base_model["model_id"] != runner.BASE_MODEL_ID:
        raise AssertionError(f"base model id mismatch: {base_model['model_id']}")
    return base_path


def validate_mmap(payload: dict[str, Any]) -> None:
    mmap_flags = payload.get("mmap")
    if not isinstance(mmap_flags, dict):
        raise AssertionError("mmap must be an object")
    if mmap_flags.get("use_mmap") is not True:
        raise AssertionError("10.3 must load model with use_mmap=true")
    if mmap_flags.get("use_mlock") is not False:
        raise AssertionError("10.3 must load model with use_mlock=false")
    if mmap_flags.get("n_gpu_layers") != 0:
        raise AssertionError("base open smoke should keep n_gpu_layers=0 for stable RSS accounting")


def validate_lifecycle(payload: dict[str, Any]) -> None:
    lifecycle = payload.get("lifecycle")
    if not isinstance(lifecycle, dict):
        raise AssertionError("lifecycle must be an object")
    expected_true = (
        "backend_initialized",
        "model_loaded",
        "context_created",
        "context_freed",
        "model_freed",
        "backend_freed",
    )
    for field in expected_true:
        if lifecycle.get(field) is not True:
            raise AssertionError(f"lifecycle.{field} must be true")
    if lifecycle.get("lora_loaded") is not False:
        raise AssertionError("10.3 must not load LoRA")
    if lifecycle.get("tokens_generated") != 0:
        raise AssertionError("10.3 must not generate tokens")
    if lifecycle.get("cleanup_order") != ["llama_free", "llama_model_free", "llama_backend_free"]:
        raise AssertionError(f"cleanup order mismatch: {lifecycle.get('cleanup_order')}")


def validate_context(payload: dict[str, Any]) -> None:
    context = payload.get("context")
    if not isinstance(context, dict):
        raise AssertionError("context must be an object")
    require_fields(
        context,
        ("requested_n_ctx", "actual_n_ctx", "requested_n_threads", "actual_n_threads"),
        "context",
    )
    if context["requested_n_ctx"] <= 0 or context["actual_n_ctx"] <= 0:
        raise AssertionError(f"context sizes must be positive: {context}")
    if context["requested_n_threads"] <= 0 or context["actual_n_threads"] <= 0:
        raise AssertionError(f"context threads must be positive: {context}")


def validate_model_metadata(payload: dict[str, Any]) -> None:
    metadata = payload.get("model_metadata")
    if not isinstance(metadata, dict):
        raise AssertionError("model_metadata must be an object")
    require_fields(
        metadata,
        (
            "llama_model_size_bytes",
            "llama_model_n_params",
            "llama_model_n_layer",
            "llama_model_desc",
        ),
        "model_metadata",
    )
    for field in ("llama_model_size_bytes", "llama_model_n_params", "llama_model_n_layer"):
        if not isinstance(metadata[field], int) or metadata[field] <= 0:
            raise AssertionError(f"model_metadata.{field} must be a positive integer")
    if not isinstance(metadata["llama_model_desc"], str):
        raise AssertionError("model_metadata.llama_model_desc must be a string")


def validate_runtime_support(payload: dict[str, Any]) -> None:
    support = payload.get("runtime_support")
    if not isinstance(support, dict):
        raise AssertionError("runtime_support must be an object")
    require_fields(
        support,
        ("supports_mmap", "supports_mlock", "supports_gpu_offload", "llama_max_devices"),
        "runtime_support",
    )
    if support["supports_mmap"] is not True:
        raise AssertionError("installed llama.cpp must report mmap support for this smoke")
    if not isinstance(support["llama_max_devices"], int) or support["llama_max_devices"] < 0:
        raise AssertionError("runtime_support.llama_max_devices must be a non-negative integer")


def validate_build_metadata(payload: dict[str, Any]) -> None:
    metadata = payload.get("build_metadata")
    if not isinstance(metadata, dict):
        raise AssertionError("build_metadata must be an object")
    required = (
        "source",
        "cc",
        "c_standard",
        "pkg_config_modules",
        "pkg_config_cflags_libs",
        "llama_pkg_config_version",
        "ggml_pkg_config_version",
        "llama_prefix",
        "ggml_prefix",
        "llama_header",
        "ggml_header",
        "libllama",
        "libggml",
    )
    require_fields(metadata, required, "build_metadata")
    if metadata["source"] != "flux/runtime/llamacpp_base_open_smoke.c":
        raise AssertionError("build_metadata source mismatch")
    if metadata["pkg_config_modules"] != "llama ggml":
        raise AssertionError("build_metadata must record pkg-config modules")
    for field in ("llama_header", "ggml_header", "libllama", "libggml"):
        if not Path(metadata[field]).exists():
            raise AssertionError(f"build_metadata path does not exist: {field}={metadata[field]}")


def validate_command(payload: dict[str, Any], base_path: Path) -> None:
    command = payload.get("command")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("command must be an array of strings")
    if len(command) != 4:
        raise AssertionError(f"base open smoke command should be binary, base, ctx, threads: {command}")
    if Path(command[1]).resolve() != base_path:
        raise AssertionError("command base path mismatch")
    if any("--lora" in item for item in command):
        raise AssertionError("10.3 command must not include LoRA flags")
    for value in command[2:]:
        if int(value) <= 0:
            raise AssertionError(f"command ctx/thread values must be positive: {command}")


def validate_metrics(payload: dict[str, Any], base_path: Path) -> None:
    metrics = payload.get("metrics")
    timing = payload.get("timing")
    if not isinstance(metrics, dict):
        raise AssertionError("metrics must be an object")
    if not isinstance(timing, dict):
        raise AssertionError("timing must be an object")

    positive = (
        "model_load_ms",
        "context_create_ms",
        "total_ms",
        "max_rss_mib",
        "mapped_mib",
        "rss_mib",
    )
    for field in positive:
        require_numeric(metrics, field, positive=True)
    for field in (
        "ggml_backend_load_all_ms",
        "backend_init_ms",
        "context_free_ms",
        "model_free_ms",
        "backend_free_ms",
        "free_ms",
        "rss_before_mib",
        "rss_after_model_load_mib",
        "rss_after_context_init_mib",
        "rss_after_backend_free_mib",
    ):
        require_numeric(metrics, field)
    if metrics["mapped_bytes"] != base_path.stat().st_size:
        raise AssertionError("metrics.mapped_bytes must equal base GGUF bytes")
    assert_close(metrics["mapped_mib"], adpt_v1.bytes_to_mib(base_path.stat().st_size), "mapped_mib")
    if metrics["max_rss_bytes"] <= 0:
        raise AssertionError("metrics.max_rss_bytes must be positive")
    for field, value in timing.items():
        if field in metrics and metrics[field] != value:
            raise AssertionError(f"timing.{field} must match metrics.{field}")


def validate_benchmark(payload: dict[str, Any], base_path: Path) -> None:
    benchmark = payload.get("benchmark")
    if not isinstance(benchmark, dict):
        raise AssertionError("benchmark must be an object")
    adpt_v1.validate_benchmark_v1_record(benchmark)
    expected = {
        "adapter": "none",
        "domain": "base",
        "status": "smoke",
        "backend": "llama.cpp-c-api",
        "base_model_id": runner.BASE_MODEL_ID,
        "cache_hit": False,
        "cache_items": 0,
        "attach_ms": 0.0,
        "first_token_ms": 0.0,
        "generate_ms": 0.0,
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "ok": True,
    }
    wrong = {field: (benchmark.get(field), value) for field, value in expected.items() if benchmark.get(field) != value}
    if wrong:
        raise AssertionError(f"benchmark field mismatch: {wrong}")
    assert_close(benchmark["size_mib"], adpt_v1.bytes_to_mib(base_path.stat().st_size), "benchmark.size_mib")
    assert_close(benchmark["mapped_mib"], adpt_v1.bytes_to_mib(base_path.stat().st_size), "benchmark.mapped_mib")
    if benchmark["prompt_hash"] != adpt_v1.prompt_sha256(runner.PROMPT_HASH_MARKER):
        raise AssertionError("benchmark prompt_hash marker mismatch")
    metrics = payload["metrics"]
    for field in ("load_ms", "mmap_ms", "detach_ms", "mapped_mib", "rss_mib"):
        assert_close(benchmark[field], metrics[field], f"benchmark.{field}")


def validate_generation_absent(payload: dict[str, Any]) -> None:
    generation = payload.get("generation")
    if not isinstance(generation, dict):
        raise AssertionError("generation must be an object")
    if generation.get("loaded_lora") is not False:
        raise AssertionError("generation.loaded_lora must be false")
    if generation.get("generated_tokens") != 0:
        raise AssertionError("generation.generated_tokens must be zero")
    if "lora_adapter" in payload:
        raise AssertionError("10.3 benchmark must not include a lora_adapter object")
    notes = payload.get("timing_notes")
    if not isinstance(notes, str):
        raise AssertionError("timing_notes must be a string")
    for required in ("llama_model_load_from_file", "use_mmap=true", "use_mlock=false", "without LoRA attach"):
        if required not in notes:
            raise AssertionError(f"timing_notes missing {required}")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "created_at",
            "ok",
            "backend",
            "operation",
            "base_model",
            "mmap",
            "context",
            "lifecycle",
            "model_metadata",
            "runtime_support",
            "build_metadata",
            "command",
            "timing",
            "metrics",
            "benchmark",
            "generation",
            "timing_notes",
            "stdout",
            "stderr_excerpt",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "10.3 In-Process Base Model Open Smoke":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("10.3 benchmark must be ok")
    if payload["backend"] != "llama.cpp-c-api":
        raise AssertionError(f"unexpected backend: {payload['backend']}")
    if payload["operation"] != "base_model_open_context_free":
        raise AssertionError(f"unexpected operation: {payload['operation']}")

    base_path = validate_approved_base_record(payload["base_model"])
    validate_mmap(payload)
    validate_lifecycle(payload)
    validate_context(payload)
    validate_model_metadata(payload)
    validate_runtime_support(payload)
    validate_build_metadata(payload)
    validate_command(payload, base_path)
    validate_metrics(payload, base_path)
    validate_benchmark(payload, base_path)
    validate_generation_absent(payload)


def validate_ephemeral_run() -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-llamacpp-base-open-validate-") as temp_dir:
        output = Path(temp_dir) / "base_open_smoke.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_llamacpp_inprocess_base_open_smoke.py",
                "--output",
                str(output),
                "--ctx-size",
                "128",
                "--threads",
                "4",
            ],
            cwd=ROOT,
            env=env,
            timeout=90,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("10.3 validator changed repo status during ephemeral smoke run")


def main() -> int:
    validate_source()
    validate_runner_source()
    validate_cmake_target()
    validate_gate_entry()
    validate_payload(load_json(BENCHMARK))
    validate_ephemeral_run()
    print("llama.cpp in-process base open smoke validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        json.JSONDecodeError,
        subprocess.SubprocessError,
        adpt_v1.ADPTParseError,
    ) as exc:
        print(f"llama.cpp in-process base open smoke validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
