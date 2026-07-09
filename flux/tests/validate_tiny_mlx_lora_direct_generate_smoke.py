#!/usr/bin/env python3
"""Validate the Phase 14.5 tiny MLX LoRA direct generate smoke."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_direct_generate_smoke as runner
import run_tiny_mlx_lora_runtime_payload_preflight as preflight_runner


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_direct_generate_smoke.json"
PREFLIGHT = ROOT / "benchmarks" / "tiny_mlx_lora_runtime_payload_preflight.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_mlx_lora_direct_generate_smoke.py"
DOC = ROOT / "docs" / "tiny-mlx-lora-direct-generate-smoke.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"


def check_output(args: list[str]) -> str:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT, env=env).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing field: {missing[0]}")


def require_external_path(path_text: str, label: str) -> Path:
    path = runner.require_external_path(path_text, label)
    if not path.exists():
        raise AssertionError(f"{label} must exist: {path}")
    return path


def validate_doc_and_source_markers() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.5 Tiny MLX LoRA Direct Generate Smoke",
        "14.4 runtime-compatible payload preflight report",
        "mlx_lm.generate",
        "--max-tokens 8",
        "--temp 0",
        "--seed 1",
        "--max-kv-size 128",
        "external run root",
        "14.6 Flux MLX Direct Generate Backend Adapter",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"14.5 doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.5 Tiny MLX LoRA Direct Generate Smoke",
        "tiny_mlx_lora_runtime_payload_preflight.json",
        "mlx_lm",
        "generate",
        "REQUIRED_BOUNDS",
        "HF_HUB_OFFLINE",
        "adapter_payload_converted",
        "runtime_run_manifest.json",
        "executed_mlx_generate",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"14.5 runner missing markers: {missing_markers}")
    forbidden_snippets = (
        "pip install",
        "python -m pip install",
        "curl -L",
        "wget ",
        "snapshot_download(",
        "hf_hub_download(",
        "git clone",
    )
    present = [snippet for snippet in forbidden_snippets if snippet in text]
    if present:
        raise AssertionError(f"14.5 runner contains forbidden install/download/training marker: {present}")


def validate_gate_entry() -> None:
    required = "validate_tiny_mlx_lora_direct_generate_smoke.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.5 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.5 validator")


def validate_safety(payload: dict[str, Any]) -> None:
    safety = payload.get("safety")
    if not isinstance(safety, dict):
        raise AssertionError("safety must be an object")
    expected_false = (
        "training_rerun",
        "packages_installed",
        "model_downloads_attempted",
        "dataset_downloads_attempted",
        "network_access_attempted",
        "adapter_payload_converted",
        "gguf_payload_created",
        "large_adapter_artifacts_copied_to_repo",
        "system_disk_model_writes_attempted",
    )
    for field in expected_false:
        if safety.get(field) is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety.get("generation_run") is not True:
        raise AssertionError("14.5 report must record that generation ran in the builder round")
    if safety.get("system_disk_model_write_targets") != []:
        raise AssertionError("system disk model write targets must be empty")


def validate_input_binding(payload: dict[str, Any]) -> dict[str, Any]:
    preflight = load_json(PREFLIGHT)
    ref = payload["input"]["runtime_payload_preflight"]
    if ref["path"] != "benchmarks/tiny_mlx_lora_runtime_payload_preflight.json":
        raise AssertionError("14.5 must bind to the canonical 14.4 preflight report")
    if ref["sha256"] != runner.sha256_file(PREFLIGHT):
        raise AssertionError("14.5 preflight hash is stale")
    if ref["task_id"] != preflight_runner.TASK_ID or preflight["task_id"] != preflight_runner.TASK_ID:
        raise AssertionError("14.5 input is not the 14.4 preflight report")
    if ref["selected_option_id"] != "flux_mlx_direct_safetensors_generate_backend":
        raise AssertionError("14.5 must use the selected MLX direct backend option")
    if preflight["preflight_decision"]["next_implementation_task"] != runner.TASK_ID:
        raise AssertionError("14.4 report does not point at 14.5")

    adapter = payload["input"]["primary_adapter"]
    adapter_path = require_external_path(adapter["path"], "14.2 MLX adapter")
    if runner.sha256_file(adapter_path) != adapter["sha256"]:
        raise AssertionError("14.5 adapter hash mismatch")
    if adapter["format"] != "mlx_lora_safetensors":
        raise AssertionError("14.5 must use the existing MLX LoRA safetensors adapter")

    config = payload["input"]["adapter_config"]
    config_path = require_external_path(config["path"], "14.2 MLX adapter config")
    if runner.sha256_file(config_path) != config["sha256"]:
        raise AssertionError("14.5 adapter config hash mismatch")

    base = payload["input"]["base_model"]
    base_path = require_external_path(base["path"], "14.1 selected MLX base")
    if base_path.suffix == ".gguf":
        raise AssertionError("14.5 must not use GGUF for the MLX direct generate smoke")
    return preflight


def validate_command_and_environment(payload: dict[str, Any], preflight: dict[str, Any]) -> None:
    command = payload["command"]["argv"]
    selected_command = preflight["options"]["mlx_direct_backend"]["bounded_generate_command_template"]
    if command != selected_command:
        raise AssertionError("14.5 must run the command selected by the 14.4 preflight")
    if command[:4] != [payload["generation_backend"]["python"], "-m", "mlx_lm", "generate"]:
        raise AssertionError("14.5 command must use mlx_lm.generate")
    runner.require_declared_external_path(payload["generation_backend"]["python"], "14.5 external MLX python")
    for flag, expected in runner.REQUIRED_BOUNDS.items():
        if runner.argv_value(command, flag) != expected:
            raise AssertionError(f"14.5 command must keep {flag}={expected}")
    if "--prompt-cache-file" in command or "--train" in command:
        raise AssertionError("14.5 command must not train or write prompt cache files")
    require_external_path(runner.argv_value(command, "--model") or "", "14.5 model path")
    adapter_dir = require_external_path(runner.argv_value(command, "--adapter-path") or "", "14.5 adapter dir")
    if adapter_dir != Path(payload["generation_backend"]["adapter_dir"]).resolve():
        raise AssertionError("14.5 adapter dir differs from selected backend")
    if payload["command"]["timeout_seconds"] > 900:
        raise AssertionError("14.5 timeout must remain bounded")
    if payload["bounded_generation"] != {
        "max_tokens": 8,
        "temperature": 0,
        "seed": 1,
        "max_kv_size": 128,
        "timeout_seconds": payload["command"]["timeout_seconds"],
    }:
        raise AssertionError("14.5 bounded_generation summary mismatch")

    env = payload["offline_environment"]
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if env.get(key) != "1":
            raise AssertionError(f"{key} must be forced offline")
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE", "XDG_CACHE_HOME", "TMPDIR", "HOME"):
        require_external_path(env[key], key)


def validate_artifacts_and_result(payload: dict[str, Any]) -> None:
    artifacts = payload["artifacts"]
    run_root = require_external_path(artifacts["external_run_root"], "14.5 external run root")
    manifest_ref = artifacts["run_manifest"]
    manifest_path = require_external_path(manifest_ref["path"], "14.5 run manifest")
    if not runner.path_under(manifest_path, run_root):
        raise AssertionError("14.5 run manifest must stay under the external run root")
    if runner.sha256_file(manifest_path) != manifest_ref["sha256"]:
        raise AssertionError("14.5 run manifest hash mismatch")
    manifest = load_json(manifest_path)
    if manifest["manifest_kind"] != "tiny_mlx_lora_direct_generate_runtime_run":
        raise AssertionError("14.5 run manifest kind mismatch")
    if manifest["task_id"] != runner.TASK_ID:
        raise AssertionError("14.5 run manifest task mismatch")

    log = artifacts["log_file"]
    log_path = require_external_path(log["path"], "14.5 generation log")
    if not runner.path_under(log_path, run_root):
        raise AssertionError("14.5 generation log must stay under the external run root")
    if runner.sha256_file(log_path) != log["sha256"] or log["sha256"] != payload["command"]["log_sha256"]:
        raise AssertionError("14.5 generation log hash mismatch")
    if log["bytes"] <= 0:
        raise AssertionError("14.5 generation log must not be empty")
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    for term in ("mlx_lm generate", "--adapter-path", "--max-tokens 8"):
        if term not in log_text:
            raise AssertionError(f"14.5 generation log missing term {term!r}")

    result = payload["result"]
    if result["status"] != "passed":
        raise AssertionError(f"14.5 generation did not pass: {result}")
    if result["returncode"] != 0 or result["timed_out"] is not False:
        raise AssertionError("14.5 command did not complete cleanly")
    if result["execution_mode"] != "executed_mlx_generate":
        raise AssertionError("14.5 builder report must record an executed MLX generate run")
    generation = result["generation"]
    if generation["status"] != "passed" or generation["adapter_attached"] is not True:
        raise AssertionError("14.5 generation result must record attached adapter generation")
    if generation["backend"] != "mlx_lm.generate":
        raise AssertionError("14.5 generation backend mismatch")
    if not generation["generated_text"].strip():
        raise AssertionError("14.5 generated text must be non-empty")
    if runner.sha256_text(generation["generated_text"]) != generation["generated_text_sha256"]:
        raise AssertionError("14.5 generated text hash mismatch")
    if runner.sha256_text(payload["command"]["stdout_tail"]) != payload["command"]["stdout_sha256"]:
        raise AssertionError("14.5 stdout hash mismatch")
    if manifest["command"] != payload["command"] or manifest["generation"] != generation:
        raise AssertionError("14.5 run manifest differs from report")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "input",
            "generation_backend",
            "bounded_generation",
            "command",
            "offline_environment",
            "artifacts",
            "result",
            "safety",
            "next_unblocked_task",
        ),
        "14.5 report",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version mismatch")
    if payload["task_id"] != runner.TASK_ID:
        raise AssertionError("task_id mismatch")
    if payload["report_date"] != runner.REPORT_DATE:
        raise AssertionError("report_date mismatch")
    if payload["policy_doc"] != "docs/tiny-mlx-lora-direct-generate-smoke.md":
        raise AssertionError("policy_doc mismatch")
    validate_safety(payload)
    preflight = validate_input_binding(payload)
    validate_command_and_environment(payload, preflight)
    validate_artifacts_and_result(payload)
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.5 Tiny MLX LoRA Direct Generate Smoke":
        raise AssertionError("unexpected next unblocked task")


def validate_read_only() -> None:
    before = git_status_snapshot()
    payload = load_json(REPORT)
    validate_payload(payload)
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("14.5 validator changed the worktree status")


def main() -> int:
    validate_doc_and_source_markers()
    validate_gate_entry()
    validate_read_only()
    print("tiny MLX LoRA direct generate smoke validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA direct generate smoke validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
