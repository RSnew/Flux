#!/usr/bin/env python3
"""Validate the Phase 11.1 in-process llama.cpp C API generate smoke."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_c_api_generate_smoke as runner
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_c_api_generate_smoke.c"
RUNNER = ROOT / "flux" / "tests" / "run_llamacpp_c_api_generate_smoke.py"
CMAKE = ROOT / "flux" / "CMakeLists.txt"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
BENCHMARK = ROOT / "benchmarks" / "inprocess_c_api_generate_smoke.json"

EXPECTED_CLEANUP_ORDER = [
    "llama_sampler_free",
    "llama_batch_free_generation",
    "llama_batch_free_prompt",
    "llama_set_adapters_lora_NULL",
    "llama_adapter_lora_free",
    "llama_free",
    "llama_model_free",
    "llama_backend_free",
]


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing in-process C API generate benchmark: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("in-process C API generate benchmark must be a JSON object")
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


def assert_no_cli_fallback_text(text: str, *, label: str) -> None:
    forbidden = (
        "llama-cli",
        "llama_cpp_cli",
        "LLAMACPP_CLI_BACKEND",
        "run_llamacpp_c_api_backend_comparison",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"{label} contains forbidden CLI fallback markers: {present}")


def assert_no_forbidden_process_calls(text: str, *, label: str) -> None:
    forbidden = ("popen(", "system(", "execv", "posix_spawn")
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"{label} contains forbidden process invocation: {present}")


def scan_payload_for_cli_markers(value: Any, path: str = "$") -> None:
    forbidden = ("llama-cli", "llama_cpp_cli", "LLAMACPP_CLI_BACKEND")
    if isinstance(value, str):
        present = [item for item in forbidden if item in value]
        if present:
            raise AssertionError(f"payload field {path} contains forbidden CLI marker: {present}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            scan_payload_for_cli_markers(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            scan_payload_for_cli_markers(item, f"{path}.{key}")


def validate_source() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    required = (
        "#include <llama.h>",
        "#include <ggml.h>",
        "#include <ggml-backend.h>",
        "ggml_backend_load_all();",
        "llama_backend_init();",
        "model_params.use_mmap = true;",
        "model_params.use_mlock = false;",
        "model_params.n_gpu_layers = 0;",
        "llama_model_load_from_file(model_path, model_params)",
        "llama_init_from_model(model, context_params)",
        "llama_adapter_lora_init(model, lora_path)",
        "llama_set_adapters_lora(ctx, adapters, 1, scales);",
        "llama_model_get_vocab(model)",
        "llama_tokenize(",
        "llama_batch_init(prompt_token_count, 0, 1)",
        "llama_decode(ctx, prompt_batch)",
        "llama_sampler_chain_default_params()",
        "llama_sampler_chain_init(sampler_params)",
        "llama_sampler_init_greedy()",
        "llama_sampler_sample(sampler, ctx, -1)",
        "llama_token_to_piece(vocab, token, piece",
        "llama_decode(ctx, generation_batch)",
        "requested_max_tokens > 8",
        "native_generate_enabled=1",
        "fallback_backend=null",
        "llama_set_adapters_lora(ctx, NULL, 0, NULL)",
        "llama_sampler_free(sampler);",
        "llama_batch_free(generation_batch);",
        "llama_batch_free(prompt_batch);",
        "llama_adapter_lora_free(adapter);",
        "llama_free(ctx);",
        "llama_model_free(model);",
        "llama_backend_free();",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"C API generate C source missing required text: {missing}")
    assert_no_cli_fallback_text(text, label="C source")
    assert_no_forbidden_process_calls(text, label="C source")

    cleanup_start = text.find("cleanup:")
    if cleanup_start < 0:
        raise AssertionError("C API generate source missing cleanup label")
    cleanup_text = text[cleanup_start:]
    order = (
        "llama_sampler_free(sampler);",
        "llama_batch_free(generation_batch);",
        "llama_batch_free(prompt_batch);",
        "llama_set_adapters_lora(ctx, NULL, 0, NULL);",
        "llama_adapter_lora_free(adapter);",
        "llama_free(ctx);",
        "llama_model_free(model);",
        "llama_backend_free();",
    )
    positions = [cleanup_text.find(item) for item in order]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise AssertionError("C API generate cleanup order is missing or out of order")


def validate_runner_source() -> None:
    text = RUNNER.read_text(encoding="utf-8")
    required = (
        "11.1 In-Process C API Generate Smoke",
        "llamacpp_c_api_generate_smoke.c",
        "BASE_EXPECTED_SHA256 = lora_runner.BASE_EXPECTED_SHA256",
        "LORA_EXPECTED_SHA256 = lora_runner.LORA_EXPECTED_SHA256",
        "lora_runner.approved_fixture_pair()",
        "llama_tokenize",
        "llama_decode",
        "llama_sampler_init_greedy",
        "native_generate_enabled",
        "\"fallback_backend\": None",
        "TemporaryDirectory",
        "LLAMACPP_C_API_GENERATE_SMOKE_BUILD_DIR",
        "No external generator process is invoked.",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"C API generate runner missing required text: {missing}")
    assert_no_cli_fallback_text(text, label="runner")


def validate_cmake_target() -> None:
    text = CMAKE.read_text(encoding="utf-8")
    required = (
        "add_executable(llamacpp_c_api_generate_smoke EXCLUDE_FROM_ALL",
        "runtime/llamacpp_c_api_generate_smoke.c",
        "target_link_libraries(llamacpp_c_api_generate_smoke PRIVATE",
        "LLAMACPP_NATIVE_SHIM_INCLUDE_DIRS",
        "LLAMACPP_NATIVE_SHIM_LIBRARIES",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"CMake C API generate smoke target missing required text: {missing}")


def validate_gate_entry() -> None:
    required = "validate_llamacpp_c_api_generate_smoke.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 11.1 validator")
    if required not in REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 11.1 validator")


def validate_file_record(record: Any, *, label: str, expected_bytes: int, expected_sha256: str) -> Path:
    if not isinstance(record, dict):
        raise AssertionError(f"{label} must be an object")
    require_fields(record, ("path", "bytes", "sha256"), label)
    path = Path(record["path"]).resolve()
    lora_runner.validate_approved_model_path(path)
    if record["bytes"] != expected_bytes or path.stat().st_size != expected_bytes:
        raise AssertionError(f"{label} byte count mismatch: {record['bytes']}")
    digest = adpt_v1.sha256_file(path)
    if record["sha256"] != digest or digest != expected_sha256:
        raise AssertionError(f"{label} sha256 mismatch: payload={record['sha256']} actual={digest}")
    return path


def validate_artifacts(payload: dict[str, Any]) -> tuple[Path, Path]:
    base_path = validate_file_record(
        payload.get("base_model"),
        label="base_model",
        expected_bytes=runner.BASE_EXPECTED_BYTES,
        expected_sha256=runner.BASE_EXPECTED_SHA256,
    )
    if payload["base_model"].get("model_id") != runner.BASE_MODEL_ID:
        raise AssertionError("base model id mismatch")

    lora_path = validate_file_record(
        payload.get("lora_adapter"),
        label="lora_adapter",
        expected_bytes=runner.LORA_EXPECTED_BYTES,
        expected_sha256=runner.LORA_EXPECTED_SHA256,
    )
    lora = payload["lora_adapter"]
    if lora.get("adapter_id") != runner.LORA_ADAPTER_ID:
        raise AssertionError(f"LoRA adapter id mismatch: {lora.get('adapter_id')}")
    if not isinstance(lora.get("scale"), (int, float)) or lora["scale"] <= 0:
        raise AssertionError(f"LoRA scale must be positive: {lora.get('scale')}")

    package = payload.get("adapter_package")
    if not isinstance(package, dict):
        raise AssertionError("adapter_package must be an object")
    require_fields(package, ("path", "bytes", "sha256", "adapter_id", "runtime_bridge"), "adapter_package")
    package_path = Path(package["path"]).resolve()
    if package_path != runner.REAL_ADPT.resolve():
        raise AssertionError(f"adapter_package path mismatch: {package_path}")
    if package["adapter_id"] != runner.LORA_ADAPTER_ID:
        raise AssertionError("adapter_package adapter id mismatch")
    if package["bytes"] != package_path.stat().st_size:
        raise AssertionError("adapter_package byte count mismatch")
    if package["sha256"] != adpt_v1.sha256_file(package_path):
        raise AssertionError("adapter_package sha256 mismatch")
    bridge = package["runtime_bridge"]
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    if bridge["uri"] != str(lora_path):
        raise AssertionError("runtime_bridge LoRA path mismatch")
    if bridge["sha256"] != runner.LORA_EXPECTED_SHA256:
        raise AssertionError("runtime_bridge LoRA sha256 mismatch")
    if bridge["base_model"]["uri"] != str(base_path):
        raise AssertionError("runtime_bridge base path mismatch")
    if bridge["base_model"]["sha256"] != runner.BASE_EXPECTED_SHA256:
        raise AssertionError("runtime_bridge base sha256 mismatch")
    return base_path, lora_path


def validate_mmap(payload: dict[str, Any]) -> None:
    mmap_flags = payload.get("mmap")
    if not isinstance(mmap_flags, dict):
        raise AssertionError("mmap must be an object")
    if mmap_flags.get("use_mmap") is not True:
        raise AssertionError("11.1 must load model with use_mmap=true")
    if mmap_flags.get("use_mlock") is not False:
        raise AssertionError("11.1 must load model with use_mlock=false")
    if mmap_flags.get("n_gpu_layers") != 0:
        raise AssertionError("11.1 should keep n_gpu_layers=0")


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


def validate_prompt(payload: dict[str, Any]) -> None:
    prompt = payload.get("prompt")
    if not isinstance(prompt, dict):
        raise AssertionError("prompt must be an object")
    require_fields(prompt, ("text", "prompt_hash", "tokenized", "decoded", "prompt_token_count"), "prompt")
    if prompt["text"] != runner.DEFAULT_PROMPT:
        raise AssertionError(f"checked-in benchmark prompt drifted: {prompt['text']!r}")
    if prompt["prompt_hash"] != adpt_v1.prompt_sha256(prompt["text"]):
        raise AssertionError("prompt hash mismatch")
    if prompt["tokenized"] is not True or prompt["decoded"] is not True:
        raise AssertionError("prompt must be tokenized and decoded in-process")
    if not isinstance(prompt["prompt_token_count"], int) or prompt["prompt_token_count"] <= 0:
        raise AssertionError("prompt_token_count must be positive")


def validate_generation(payload: dict[str, Any]) -> None:
    generation = payload.get("generation")
    if not isinstance(generation, dict):
        raise AssertionError("generation must be an object")
    required = (
        "native_generate_enabled",
        "attach_detach_capable",
        "fallback_backend",
        "fallback_reason",
        "tokenizer",
        "prompt_decode",
        "sampler",
        "generated_token_decode",
        "generated_tokens",
        "generated_decode_count",
        "generated_token_ids",
        "generated_text",
        "generated_text_hex",
        "generated_text_sha256",
        "generated_text_preview",
        "generated_text_truncated",
        "first_token_ms",
        "generate_ms",
    )
    require_fields(generation, required, "generation")
    if generation["native_generate_enabled"] is not True:
        raise AssertionError("generation.native_generate_enabled must be true")
    if generation["attach_detach_capable"] is not True:
        raise AssertionError("generation.attach_detach_capable must be true")
    if generation["fallback_backend"] is not None or generation["fallback_reason"] is not None:
        raise AssertionError("11.1 must not record a fallback backend")
    expected_steps = {
        "tokenizer": "llama_tokenize",
        "prompt_decode": "llama_decode",
        "sampler": "llama_sampler_init_greedy",
        "generated_token_decode": "llama_decode",
    }
    wrong = {field: generation.get(field) for field, expected in expected_steps.items() if generation.get(field) != expected}
    if wrong:
        raise AssertionError(f"generation step mismatch: {wrong}")
    tokens = generation["generated_tokens"]
    if not isinstance(tokens, int) or not 1 <= tokens <= 8:
        raise AssertionError(f"generated token count must be 1..8: {tokens}")
    if generation["generated_decode_count"] != tokens:
        raise AssertionError("generated_decode_count must match generated_tokens")
    ids = generation["generated_token_ids"]
    if not isinstance(ids, list) or len(ids) != tokens or not all(isinstance(item, int) for item in ids):
        raise AssertionError(f"generated_token_ids mismatch: {ids}")
    generated_bytes = bytes.fromhex(generation["generated_text_hex"])
    if not generated_bytes:
        raise AssertionError("generated_text_hex must contain decoded token bytes")
    if hashlib.sha256(generated_bytes).hexdigest() != generation["generated_text_sha256"]:
        raise AssertionError("generated_text_sha256 mismatch")
    if generated_bytes.decode("utf-8", errors="replace") != generation["generated_text"]:
        raise AssertionError("generated_text must decode from generated_text_hex")
    require_numeric(generation, "first_token_ms", positive=True)
    require_numeric(generation, "generate_ms", positive=True)
    if generation["generate_ms"] < generation["first_token_ms"]:
        raise AssertionError("generate_ms must be >= first_token_ms")
    if generation["generated_text_truncated"] is not False:
        raise AssertionError("11.1 generated text should not be truncated")


def validate_lifecycle(payload: dict[str, Any]) -> None:
    lifecycle = payload.get("lifecycle")
    if not isinstance(lifecycle, dict):
        raise AssertionError("lifecycle must be an object")
    expected_true = (
        "backend_initialized",
        "model_loaded",
        "context_created",
        "lora_loaded",
        "lora_attach_succeeded",
        "sampler_created",
        "prompt_batch_freed",
        "generation_batch_freed",
        "sampler_freed",
        "lora_detach_attempted",
        "lora_detached",
        "lora_freed",
        "context_freed",
        "model_freed",
        "backend_freed",
    )
    for field in expected_true:
        if lifecycle.get(field) is not True:
            raise AssertionError(f"lifecycle.{field} must be true")
    for field in ("attach_result", "detach_result", "prompt_decode_result", "last_decode_result"):
        if lifecycle.get(field) != 0:
            raise AssertionError(f"lifecycle.{field} must be 0: {lifecycle.get(field)}")
    tokens = lifecycle.get("tokens_generated")
    if not isinstance(tokens, int) or not 1 <= tokens <= 8:
        raise AssertionError(f"lifecycle.tokens_generated must be 1..8: {tokens}")
    if lifecycle.get("active_lora_count_after_detach") != 0:
        raise AssertionError("LoRA adapter must be cleared after detach")
    if lifecycle.get("cleanup_order") != EXPECTED_CLEANUP_ORDER:
        raise AssertionError(f"cleanup order mismatch: {lifecycle.get('cleanup_order')}")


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
            "vocab_n_tokens",
        ),
        "model_metadata",
    )
    for field in ("llama_model_size_bytes", "llama_model_n_params", "llama_model_n_layer", "vocab_n_tokens"):
        if not isinstance(metadata[field], int) or metadata[field] <= 0:
            raise AssertionError(f"model_metadata.{field} must be a positive integer")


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
        raise AssertionError("runtime_support.llama_max_devices must be non-negative")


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
    if metadata["source"] != "flux/runtime/llamacpp_c_api_generate_smoke.c":
        raise AssertionError("build_metadata source mismatch")
    if metadata["pkg_config_modules"] != "llama ggml":
        raise AssertionError("build_metadata must record pkg-config modules")
    for field in ("llama_header", "ggml_header", "libllama", "libggml"):
        if not Path(metadata[field]).exists():
            raise AssertionError(f"build_metadata path does not exist: {field}={metadata[field]}")


def validate_command(payload: dict[str, Any], base_path: Path, lora_path: Path) -> None:
    command = payload.get("command")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("command must be an array of strings")
    if len(command) != 8:
        raise AssertionError(f"C API generate command should be binary, base, lora, prompt, tokens, ctx, threads, scale: {command}")
    if Path(command[1]).resolve() != base_path:
        raise AssertionError("command base path mismatch")
    if Path(command[2]).resolve() != lora_path:
        raise AssertionError("command LoRA path mismatch")
    if command[3] != runner.DEFAULT_PROMPT:
        raise AssertionError("command prompt mismatch")
    if not 1 <= int(command[4]) <= 8:
        raise AssertionError(f"command token count must be 1..8: {command}")
    if int(command[5]) <= 0 or int(command[6]) <= 0 or float(command[7]) <= 0:
        raise AssertionError(f"command ctx/thread/scale values must be positive: {command}")
    scan_payload_for_cli_markers(command, "$.command")


def validate_metrics(payload: dict[str, Any], base_path: Path, lora_path: Path) -> None:
    metrics = payload.get("metrics")
    timing = payload.get("timing")
    if not isinstance(metrics, dict):
        raise AssertionError("metrics must be an object")
    if not isinstance(timing, dict):
        raise AssertionError("timing must be an object")

    positive = (
        "load_ms",
        "model_load_ms",
        "context_create_ms",
        "lora_load_ms",
        "prompt_decode_ms",
        "generated_decode_ms",
        "first_token_ms",
        "generate_ms",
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
        "attach_ms",
        "tokenize_ms",
        "sampler_init_ms",
        "sampling_ms",
        "detach_ms",
        "sampler_free_ms",
        "prompt_batch_free_ms",
        "generation_batch_free_ms",
        "lora_free_ms",
        "context_free_ms",
        "model_free_ms",
        "backend_free_ms",
        "free_ms",
        "rss_before_mib",
        "rss_after_model_load_mib",
        "rss_after_lora_attach_mib",
        "rss_after_prompt_decode_mib",
        "rss_after_generate_mib",
        "rss_after_backend_free_mib",
    ):
        require_numeric(metrics, field)
    if metrics["generate_ms"] < metrics["first_token_ms"]:
        raise AssertionError("metrics.generate_ms must be >= metrics.first_token_ms")
    expected_mapped = base_path.stat().st_size + lora_path.stat().st_size
    if metrics["mapped_bytes"] != expected_mapped:
        raise AssertionError("metrics.mapped_bytes must equal base plus LoRA GGUF bytes")
    assert_close(metrics["mapped_mib"], adpt_v1.bytes_to_mib(expected_mapped), "mapped_mib")
    if metrics["max_rss_bytes"] <= 0:
        raise AssertionError("metrics.max_rss_bytes must be positive")
    for field, value in timing.items():
        if field in metrics and metrics[field] != value:
            raise AssertionError(f"timing.{field} must match metrics.{field}")


def validate_benchmark(payload: dict[str, Any], base_path: Path, lora_path: Path) -> None:
    benchmark = payload.get("benchmark")
    if not isinstance(benchmark, dict):
        raise AssertionError("benchmark must be an object")
    adpt_v1.validate_benchmark_v1_record(benchmark)
    expected = {
        "adapter": runner.LORA_ADAPTER_ID,
        "domain": "law",
        "status": "candidate",
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "base_model_id": runner.BASE_MODEL_ID,
        "cache_hit": False,
        "cache_items": 1,
        "kv_cache_bytes": 0,
        "kv_reuse_hit": False,
        "kv_reuse_tokens": 0,
        "ok": True,
    }
    wrong = {field: (benchmark.get(field), value) for field, value in expected.items() if benchmark.get(field) != value}
    if wrong:
        raise AssertionError(f"benchmark field mismatch: {wrong}")
    assert_close(benchmark["size_mib"], adpt_v1.bytes_to_mib(lora_path.stat().st_size), "benchmark.size_mib")
    assert_close(
        benchmark["mapped_mib"],
        adpt_v1.bytes_to_mib(base_path.stat().st_size + lora_path.stat().st_size),
        "benchmark.mapped_mib",
    )
    if benchmark["prompt_hash"] != payload["prompt"]["prompt_hash"]:
        raise AssertionError("benchmark prompt hash mismatch")
    require_numeric(benchmark, "first_token_ms", positive=True)
    require_numeric(benchmark, "generate_ms", positive=True)
    metrics = payload["metrics"]
    for field in ("load_ms", "mmap_ms", "attach_ms", "first_token_ms", "generate_ms", "detach_ms", "mapped_mib", "rss_mib"):
        assert_close(benchmark[field], metrics[field], f"benchmark.{field}")


def validate_benchmark_extensions(payload: dict[str, Any]) -> None:
    extensions = payload.get("benchmark_extensions")
    if not isinstance(extensions, dict):
        raise AssertionError("benchmark_extensions must be an object")
    require_fields(
        extensions,
        (
            "native_generate_enabled",
            "fallback_backend",
            "generated_tokens",
            "first_token_ms",
            "generate_ms",
            "mmap",
            "cleanup_order",
        ),
        "benchmark_extensions",
    )
    if extensions["native_generate_enabled"] is not True:
        raise AssertionError("benchmark_extensions.native_generate_enabled must be true")
    if extensions["fallback_backend"] is not None:
        raise AssertionError("benchmark_extensions.fallback_backend must be null")
    if extensions["generated_tokens"] != payload["generation"]["generated_tokens"]:
        raise AssertionError("benchmark_extensions generated token count mismatch")
    if extensions["cleanup_order"] != EXPECTED_CLEANUP_ORDER:
        raise AssertionError("benchmark_extensions cleanup order mismatch")
    if extensions["mmap"] != payload["mmap"]:
        raise AssertionError("benchmark_extensions mmap flags must match payload mmap")
    assert_close(extensions["first_token_ms"], payload["benchmark"]["first_token_ms"], "extensions.first_token_ms")
    assert_close(extensions["generate_ms"], payload["benchmark"]["generate_ms"], "extensions.generate_ms")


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
            "native_generate_enabled",
            "fallback_backend",
            "base_model",
            "lora_adapter",
            "adapter_package",
            "mmap",
            "context",
            "prompt",
            "generation",
            "lifecycle",
            "model_metadata",
            "runtime_support",
            "build_metadata",
            "command",
            "timing",
            "metrics",
            "benchmark",
            "benchmark_extensions",
            "timing_notes",
            "stdout",
            "stderr_excerpt",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "11.1 In-Process C API Generate Smoke":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("11.1 benchmark must be ok")
    if payload["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError(f"unexpected backend: {payload['backend']}")
    if payload["operation"] != "native_generate":
        raise AssertionError(f"unexpected operation: {payload['operation']}")
    if payload["native_generate_enabled"] is not True:
        raise AssertionError("payload.native_generate_enabled must be true")
    if payload["fallback_backend"] is not None:
        raise AssertionError("payload.fallback_backend must be null")
    scan_payload_for_cli_markers(payload)

    base_path, lora_path = validate_artifacts(payload)
    validate_mmap(payload)
    validate_context(payload)
    validate_prompt(payload)
    validate_generation(payload)
    validate_lifecycle(payload)
    validate_model_metadata(payload)
    validate_runtime_support(payload)
    validate_build_metadata(payload)
    validate_command(payload, base_path, lora_path)
    validate_metrics(payload, base_path, lora_path)
    validate_benchmark(payload, base_path, lora_path)
    validate_benchmark_extensions(payload)


def validate_ephemeral_run() -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-llamacpp-c-api-generate-validate-") as temp_dir:
        output = Path(temp_dir) / "generate_smoke.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_llamacpp_c_api_generate_smoke.py",
                "--output",
                str(output),
                "--prompt",
                runner.DEFAULT_PROMPT,
                "--tokens",
                "4",
                "--ctx-size",
                "256",
                "--threads",
                "4",
                "--scale",
                "1.0",
            ],
            cwd=ROOT,
            env=env,
            timeout=240,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("11.1 validator changed repo status during ephemeral smoke run")


def main() -> int:
    validate_source()
    validate_runner_source()
    validate_cmake_target()
    validate_gate_entry()
    validate_payload(load_json(BENCHMARK))
    validate_ephemeral_run()
    print("llama.cpp in-process C API generate smoke validation ok")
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
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"llama.cpp in-process C API generate smoke validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
