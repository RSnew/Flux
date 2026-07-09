#!/usr/bin/env python3
"""Validate the real llama.cpp LoRA attach smoke benchmark JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmarks" / "real_llama_lora_attach_smoke.json"


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing real llama smoke benchmark: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("real llama smoke benchmark must be a JSON object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def validate_approved_path(path_text: str) -> Path:
    path = Path(path_text).resolve()
    if str(path).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"path is on system data volume: {path}")
    approved_roots = [
        root.resolve()
        for root in validate_real_llama_fixture_pair.APPROVED_ROOTS
        if root.exists()
    ]
    if not any(str(path).startswith(str(root) + "/") or path == root for root in approved_roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {path}")
    return path


def validate_command(command: Any) -> None:
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("command must be an array of strings")
    joined = " ".join(command)
    for required in ("llama-cli", "--lora", "--mmap", "--single-turn"):
        if required not in joined:
            raise AssertionError(f"real smoke command missing {required}: {joined}")
    if "--no-conversation" in command:
        raise AssertionError("--no-conversation must not be used; llama-cli rejects it")


def validate_artifact(payload: dict[str, Any], key: str, expected_relative: Path) -> Path:
    value = payload.get(key)
    if not isinstance(value, dict):
        raise AssertionError(f"{key} must be an object")
    require_fields(value, ("path", "bytes", "sha256"), key)
    path = validate_approved_path(value["path"])
    expected_root = validate_real_llama_fixture_pair.approved_fixture_root()
    expected_path = (expected_root / expected_relative).resolve()
    if path != expected_path:
        raise AssertionError(f"{key} path mismatch: {path} != {expected_path}")
    stat_size = path.stat().st_size
    if value["bytes"] != stat_size:
        raise AssertionError(f"{key} byte count mismatch: {value['bytes']} != {stat_size}")
    digest = validate_real_llama_fixture_pair.sha256_file(path)
    if value["sha256"] != digest:
        raise AssertionError(f"{key} sha256 mismatch: {value['sha256']} != {digest}")
    return path


def validate_environment(environment: Any) -> None:
    if not isinstance(environment, dict):
        raise AssertionError("environment must be an object")
    require_fields(environment, ("LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"), "environment")
    for key in ("LLAMA_CACHE", "HF_HOME", "HF_HUB_CACHE"):
        validate_approved_path(environment[key])


def validate_metrics(payload: dict[str, Any]) -> None:
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict):
        raise AssertionError("metrics must be an object")
    require_fields(
        metrics,
        (
            "elapsed_ms",
            "first_token_ms",
            "wall_ms",
            "max_rss_bytes",
            "max_rss_mib",
            "generation_tps",
            "swaps",
        ),
        "metrics",
    )
    for field in ("elapsed_ms", "first_token_ms", "wall_ms", "max_rss_mib"):
        if not isinstance(metrics[field], (int, float)) or isinstance(metrics[field], bool):
            raise AssertionError(f"metrics.{field} must be numeric")
        if metrics[field] <= 0:
            raise AssertionError(f"metrics.{field} must be positive: {metrics[field]}")
    if not isinstance(metrics["max_rss_bytes"], int) or metrics["max_rss_bytes"] <= 0:
        raise AssertionError("metrics.max_rss_bytes must be a positive integer")
    if metrics["swaps"] != 0:
        raise AssertionError(f"real smoke should not swap: {metrics['swaps']}")
    if metrics["first_token_ms"] > metrics["wall_ms"]:
        raise AssertionError("first_token_ms cannot exceed wall_ms")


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
            "environment",
            "base_model",
            "lora_adapter",
            "prompt",
            "generated_text",
            "metrics",
            "benchmark",
            "timing_notes",
            "output_sha256",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "8.4 Real LoRA Attach Smoke":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("real llama LoRA attach smoke did not pass")
    if payload["backend"] != "llama.cpp":
        raise AssertionError(f"unexpected backend: {payload['backend']}")
    if not isinstance(payload["generated_text"], str) or not payload["generated_text"].strip():
        raise AssertionError("generated_text must be non-empty")

    validate_command(payload["command"])
    validate_environment(payload["environment"])
    base_path = validate_artifact(
        payload,
        "base_model",
        Path("base/tinyllama-1.1b-chat-v1.0.Q2_K.gguf"),
    )
    lora_path = validate_artifact(
        payload,
        "lora_adapter",
        Path("lora/Bob-tinyllma-law-lora-f16.gguf"),
    )
    validate_metrics(payload)

    benchmark = payload["benchmark"]
    if not isinstance(benchmark, dict):
        raise AssertionError("benchmark must be an object")
    adpt_v1.validate_benchmark_v1_record(benchmark)
    if benchmark["adapter"] != "Bob-tinyllma-law-lora-f16":
        raise AssertionError("benchmark adapter id mismatch")
    if benchmark["backend"] != "llama.cpp":
        raise AssertionError("benchmark backend mismatch")
    if benchmark["base_model_id"] != "tinyllama-1.1b-chat-v1.0.Q2_K":
        raise AssertionError("benchmark base_model_id mismatch")
    if benchmark["ok"] is not True:
        raise AssertionError("benchmark ok must be true")
    expected_mapped_mib = round((base_path.stat().st_size + lora_path.stat().st_size) / adpt_v1.MIB, 6)
    if benchmark["mapped_mib"] != expected_mapped_mib:
        raise AssertionError(f"mapped_mib mismatch: {benchmark['mapped_mib']} != {expected_mapped_mib}")
    if benchmark["rss_mib"] != payload["metrics"]["max_rss_mib"]:
        raise AssertionError("benchmark rss_mib must match metrics.max_rss_mib")
    if "attach_ms is 0.0 and load_ms includes attach" not in payload["timing_notes"]:
        raise AssertionError("timing notes must explain llama-cli attach timing granularity")


def main() -> int:
    validate_payload(load_json(BENCHMARK))
    print("real llama LoRA attach smoke benchmark validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"real llama LoRA attach smoke validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
