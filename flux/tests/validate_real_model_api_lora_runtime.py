#!/usr/bin/env python3
"""Validate the Phase 9.3 real Model API llama.cpp-cli benchmark JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmarks" / "real_model_api_lora_runtime.json"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing real Model API benchmark: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("real Model API benchmark must be a JSON object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def assert_close(actual: float, expected: float, label: str, tolerance: float = 0.000001) -> None:
    if abs(float(actual) - float(expected)) > tolerance:
        raise AssertionError(f"{label} mismatch: {actual} != {expected}")


def approved_model_fixture_path(path_text: str) -> Path:
    path = Path(path_text).resolve()
    if str(path).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"path is on system data volume: {path}")
    roots = [
        root.resolve()
        for root in validate_real_llama_fixture_pair.APPROVED_ROOTS
        if root.exists()
    ]
    if not any(str(path).startswith(str(root) + "/") or path == root for root in roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {path}")
    return path


def command_value(command: list[str], flag: str) -> str:
    try:
        index = command.index(flag)
    except ValueError as exc:
        raise AssertionError(f"command missing flag {flag}: {command}") from exc
    try:
        return command[index + 1]
    except IndexError as exc:
        raise AssertionError(f"command flag {flag} missing value: {command}") from exc


def validate_command(command: Any, payload: dict[str, Any]) -> None:
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("command must be an array of strings")
    required_flags = (
        "--mmap",
        "--lora",
        "--single-turn",
        "--offline",
        "--no-warmup",
        "--simple-io",
        "--no-display-prompt",
    )
    missing = [flag for flag in required_flags if flag not in command]
    if missing:
        raise AssertionError(f"llama-cli command missing flags {missing}: {command}")
    if "--lora-scaled" in command:
        raise AssertionError("scale=1.0 smoke must use --lora, not --lora-scaled")
    if command_value(command, "-m") != payload["base_model"]["path"]:
        raise AssertionError("command base model path does not match benchmark")
    if command_value(command, "--lora") != payload["lora_adapter"]["path"]:
        raise AssertionError("command LoRA path does not match benchmark")
    if command_value(command, "-p") != payload["prompt"]:
        raise AssertionError("command prompt does not match benchmark")
    if command_value(command, "-n") != str(payload["model_api"]["generate"]["max_tokens"]):
        raise AssertionError("command token count does not match Model.generate response")


def validate_environment(environment: Any) -> None:
    if not isinstance(environment, dict):
        raise AssertionError("environment must be an object")
    require_fields(environment, ("LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"), "environment")
    for key in ("LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"):
        approved_model_fixture_path(environment[key])


def validate_file_record(
    payload: dict[str, Any],
    key: str,
    *,
    expected_path: Path | None = None,
    approved_fixture: bool,
) -> Path:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} must be an object")
    require_fields(value, ("path", "bytes", "sha256"), key)
    path = approved_model_fixture_path(value["path"]) if approved_fixture else Path(value["path"]).resolve()
    if expected_path is not None and path != expected_path.resolve():
        raise AssertionError(f"{key} path mismatch: {path} != {expected_path.resolve()}")
    if path.stat().st_size != value["bytes"]:
        raise AssertionError(f"{key} byte count mismatch: {value['bytes']} != {path.stat().st_size}")
    digest = adpt_v1.sha256_file(path)
    if digest != value["sha256"]:
        raise AssertionError(f"{key} sha256 mismatch: {value['sha256']} != {digest}")
    return path


def validate_metrics(payload: dict[str, Any]) -> None:
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        raise AssertionError("metrics must be an object")
    required = (
        "load_ms",
        "model_open_ms",
        "mmap_ms",
        "attach_ms",
        "first_token_ms",
        "generate_ms",
        "detach_ms",
        "wall_ms",
        "llama_cli_wall_ms",
        "rss_mib",
        "max_rss_bytes",
        "mapped_mib",
        "gguf_mapped_mib",
        "adpt_mapped_mib",
        "cache_hit",
        "cache_items",
    )
    require_fields(metrics, required, "metrics")
    for field in (
        "load_ms",
        "model_open_ms",
        "mmap_ms",
        "attach_ms",
        "first_token_ms",
        "generate_ms",
        "detach_ms",
        "wall_ms",
        "llama_cli_wall_ms",
        "rss_mib",
        "mapped_mib",
        "gguf_mapped_mib",
        "adpt_mapped_mib",
    ):
        if not isinstance(metrics[field], (int, float)) or isinstance(metrics[field], bool):
            raise AssertionError(f"metrics.{field} must be numeric")
        if metrics[field] < 0:
            raise AssertionError(f"metrics.{field} must be non-negative")
    for field in ("first_token_ms", "generate_ms", "wall_ms", "rss_mib", "mapped_mib"):
        if metrics[field] <= 0:
            raise AssertionError(f"metrics.{field} must be positive")
    if not isinstance(metrics["max_rss_bytes"], int) or metrics["max_rss_bytes"] <= 0:
        raise AssertionError("metrics.max_rss_bytes must be a positive integer")
    if metrics["cache_hit"] is not False:
        raise AssertionError("9.3 single cold API smoke should record cache_hit=false")
    if metrics["cache_items"] != 1:
        raise AssertionError(f"expected one ADPT cache item: {metrics['cache_items']}")


def validate_model_api(payload: dict[str, Any]) -> None:
    model_api = payload.get("model_api")
    if not isinstance(model_api, dict):
        raise AssertionError("model_api must be an object")
    require_fields(model_api, ("open", "attach", "generate", "detach"), "model_api")
    open_record = model_api["open"]
    if open_record["operation"] != "Model.open":
        raise AssertionError(f"unexpected open operation: {open_record}")
    if open_record["backend"] != adpt_v1.LLAMACPP_CLI_BACKEND:
        raise AssertionError(f"open backend mismatch: {open_record}")
    if open_record["base_path"] != payload["base_model"]["path"]:
        raise AssertionError("Model.open base_path does not match benchmark base path")

    adpt_v1.validate_runtime_success_response(model_api["attach"])
    adpt_v1.validate_runtime_generate_response(model_api["generate"])
    adpt_v1.validate_runtime_success_response(model_api["detach"])
    if model_api["attach"]["operation"] != "Model.attach_adapter":
        raise AssertionError("attach operation mismatch")
    if model_api["generate"]["operation"] != "Model.generate":
        raise AssertionError("generate operation mismatch")
    if model_api["detach"]["operation"] != "Model.detach_adapter":
        raise AssertionError("detach operation mismatch")
    if not model_api["attach"]["attached_adapters"]:
        raise AssertionError("attach response must include the real adapter")
    if not model_api["generate"]["attached_adapters"]:
        raise AssertionError("generate response must preserve attached adapter state")
    if model_api["detach"]["attached_adapters"]:
        raise AssertionError("detach must leave the model with no attached adapters")
    if model_api["generate"]["text"] != payload["generated_text"]:
        raise AssertionError("generated_text must match Model.generate text")
    if model_api["generate"]["prompt_hash"] != payload["prompt_hash"]:
        raise AssertionError("Model.generate prompt hash mismatch")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "ok",
            "backend",
            "llama_cli_path",
            "llama_cli_version",
            "command",
            "timed_command",
            "environment",
            "base_model",
            "adapter_package",
            "lora_adapter",
            "prompt",
            "prompt_hash",
            "generated_text",
            "model_api",
            "metrics",
            "benchmark",
            "timing_notes",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "9.3 Real Model API Smoke":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("9.3 benchmark must be ok")
    if payload["backend"] != adpt_v1.LLAMACPP_CLI_BACKEND:
        raise AssertionError(f"unexpected backend: {payload['backend']}")
    if not isinstance(payload["generated_text"], str) or not payload["generated_text"].strip():
        raise AssertionError("generated_text must be non-empty")
    if payload["prompt_hash"] != adpt_v1.prompt_sha256(payload["prompt"]):
        raise AssertionError("prompt_hash mismatch")

    fixture_root = validate_real_llama_fixture_pair.approved_fixture_root()
    validate_real_llama_fixture_pair.validate_files(fixture_root)
    base_path = validate_file_record(
        payload,
        "base_model",
        expected_path=fixture_root / "base" / "tinyllama-1.1b-chat-v1.0.Q2_K.gguf",
        approved_fixture=True,
    )
    lora_path = validate_file_record(
        payload,
        "lora_adapter",
        expected_path=fixture_root / "lora" / "Bob-tinyllma-law-lora-f16.gguf",
        approved_fixture=True,
    )
    validate_file_record(
        payload,
        "adapter_package",
        expected_path=REAL_ADPT,
        approved_fixture=False,
    )

    bridge = adpt_v1.parse_adpt(REAL_ADPT).metadata["runtime_bridge"]
    if payload["base_model"]["sha256"] != bridge["base_model"]["sha256"]:
        raise AssertionError("base_model sha256 does not match ADPT runtime_bridge")
    if payload["lora_adapter"]["sha256"] != bridge["sha256"]:
        raise AssertionError("lora_adapter sha256 does not match ADPT runtime_bridge")
    if payload["adapter_package"]["adapter_id"] != "law_tinyllama_real_lora_v1":
        raise AssertionError("unexpected adapter package id")

    validate_environment(payload["environment"])
    validate_command(payload["command"], payload)
    if not isinstance(payload["timed_command"], list) or payload["timed_command"][-len(payload["command"]) :] != payload["command"]:
        raise AssertionError("timed_command must wrap the launched llama-cli command")
    validate_model_api(payload)
    validate_metrics(payload)

    benchmark = payload["benchmark"]
    if not isinstance(benchmark, dict):
        raise AssertionError("benchmark must be an object")
    adpt_v1.validate_benchmark_v1_record(benchmark)
    metrics = payload["metrics"]
    for field in (
        "load_ms",
        "mmap_ms",
        "attach_ms",
        "first_token_ms",
        "generate_ms",
        "detach_ms",
        "rss_mib",
        "mapped_mib",
    ):
        assert_close(benchmark[field], metrics[field], f"benchmark.{field}")
    if benchmark["cache_hit"] != metrics["cache_hit"]:
        raise AssertionError("benchmark cache_hit must match metrics")
    if benchmark["cache_items"] != metrics["cache_items"]:
        raise AssertionError("benchmark cache_items must match metrics")
    if benchmark["backend"] != adpt_v1.LLAMACPP_CLI_BACKEND:
        raise AssertionError("benchmark backend mismatch")
    if benchmark["base_model_id"] != payload["base_model"]["model_id"]:
        raise AssertionError("benchmark base_model_id mismatch")
    if benchmark["prompt_hash"] != payload["prompt_hash"]:
        raise AssertionError("benchmark prompt_hash mismatch")
    expected_gguf_mapped = adpt_v1.bytes_to_mib(base_path.stat().st_size + lora_path.stat().st_size)
    assert_close(metrics["gguf_mapped_mib"], expected_gguf_mapped, "metrics.gguf_mapped_mib")
    if "first_token_ms includes" not in payload["timing_notes"]:
        raise AssertionError("timing_notes must explain process-backend first token timing")


def main() -> int:
    validate_payload(load_json(BENCHMARK))
    print("real Model API llama.cpp-cli benchmark validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError, adpt_v1.ADPTParseError) as exc:
        print(f"real Model API llama.cpp-cli validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
