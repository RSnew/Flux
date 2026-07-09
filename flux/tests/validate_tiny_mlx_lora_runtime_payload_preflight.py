#!/usr/bin/env python3
"""Validate the Phase 14.4 tiny MLX LoRA runtime payload preflight report."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_candidate_runtime_bridge as bridge_runner
import run_tiny_mlx_lora_runtime_payload_preflight as runner


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_runtime_payload_preflight.json"
BRIDGE_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_candidate_runtime_bridge.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_mlx_lora_runtime_payload_preflight.py"
DOC = ROOT / "docs" / "tiny-mlx-lora-runtime-compatible-payload-preflight.md"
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
    return runner.require_external_path(path_text, label)


def require_declared_external_path(path_text: str, label: str) -> Path:
    path = Path(path_text)
    if not path.exists():
        raise AssertionError(f"{label} must exist: {path}")
    if not path.is_absolute():
        raise AssertionError(f"{label} must be absolute: {path}")
    if not any(path == root or root in path.parents for root in runner.training_smoke.PLAN_ROOTS):
        raise AssertionError(f"{label} must be declared under an approved 2T plan volume: {path}")
    return path


def argv_value(argv: list[str], flag: str) -> str | None:
    try:
        return argv[argv.index(flag) + 1]
    except (ValueError, IndexError):
        return None


def validate_doc_and_source_markers() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight",
        "14.3 bridge decision report",
        "MLX LoRA safetensors",
        "safetensors-to-GGUF-LoRA converter",
        "mlx_lm.generate",
        "selected_next_path",
        "14.5 Tiny MLX LoRA Direct Generate Smoke",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"14.4 doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight",
        "tiny_mlx_lora_candidate_runtime_bridge.json",
        "REQUIRED_MLX_GENERATE_FLAGS",
        "mlx_lm",
        "generate",
        "unsupported_adpt_package_created",
        "gguf_payload_created",
        "14.5 Tiny MLX LoRA Direct Generate Smoke",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"14.4 runner missing markers: {missing_markers}")
    forbidden_snippets = (
        "pip install",
        "python -m pip install",
        "curl -L",
        "wget ",
        "snapshot_download(",
        "hf_hub_download(",
        "git clone",
        '"lora",',
        '"--train"',
    )
    present = [snippet for snippet in forbidden_snippets if snippet in text]
    if present:
        raise AssertionError(f"14.4 runner contains forbidden install/download/training marker: {present}")


def validate_gate_entry() -> None:
    required = "validate_tiny_mlx_lora_runtime_payload_preflight.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.4 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.4 validator")


def validate_safety(payload: dict[str, Any]) -> None:
    safety = payload.get("safety")
    if not isinstance(safety, dict):
        raise AssertionError("safety must be an object")
    expected_false = (
        "training_rerun",
        "generation_run",
        "packages_installed",
        "model_downloads_attempted",
        "dataset_downloads_attempted",
        "network_access_attempted",
        "system_disk_model_writes_attempted",
        "large_adapter_artifacts_copied_to_repo",
        "unsupported_adpt_package_created",
        "gguf_payload_created",
    )
    for field in expected_false:
        if safety.get(field) is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety.get("system_disk_model_write_targets") != []:
        raise AssertionError("system disk model write targets must be empty")


def validate_input_binding(payload: dict[str, Any]) -> dict[str, Any]:
    bridge = load_json(BRIDGE_REPORT)
    bridge_ref = payload["input"]["bridge_report"]
    if bridge_ref["path"] != "benchmarks/tiny_mlx_lora_candidate_runtime_bridge.json":
        raise AssertionError("14.4 must bind to the canonical 14.3 bridge report")
    if bridge_ref["sha256"] != runner.sha256_file(BRIDGE_REPORT):
        raise AssertionError("14.4 bridge report hash is stale")
    if bridge_ref["task_id"] != bridge_runner.TASK_ID or bridge["task_id"] != bridge_runner.TASK_ID:
        raise AssertionError("14.4 input is not the 14.3 bridge report")
    if bridge["bridge_decision"]["status"] != "blocked":
        raise AssertionError("14.4 must start from the blocked 14.3 bridge decision")
    if bridge["bridge_decision"]["next_repair_task"] != runner.TASK_ID:
        raise AssertionError("14.3 report does not point at 14.4")

    adapter = payload["input"]["primary_adapter"]
    bridge_adapter = bridge["input"]["primary_adapter"]
    adapter_path = require_external_path(adapter["path"], "14.2 MLX adapter")
    if adapter["path"] != bridge_adapter["path"]:
        raise AssertionError("14.4 adapter path differs from 14.3")
    if adapter["sha256"] != bridge_adapter["sha256"] or runner.sha256_file(adapter_path) != adapter["sha256"]:
        raise AssertionError("14.4 adapter hash mismatch")
    if adapter["bytes"] != bridge_adapter["bytes"] or adapter_path.stat().st_size != adapter["bytes"]:
        raise AssertionError("14.4 adapter size mismatch")

    config = payload["input"]["adapter_config"]
    config_path = require_external_path(config["path"], "14.2 MLX adapter config")
    if runner.sha256_file(config_path) != config["sha256"]:
        raise AssertionError("14.4 adapter config hash mismatch")
    if config != bridge["input"]["adapter_config"]:
        raise AssertionError("14.4 adapter config binding differs from 14.3")

    base_path = require_external_path(payload["input"]["base_model"]["path"], "14.1 selected base")
    if str(base_path) != bridge["input"]["base_model"]["path"]:
        raise AssertionError("14.4 base path differs from 14.3")
    return bridge


def validate_converter_option(payload: dict[str, Any]) -> None:
    converter = payload["options"]["converter"]
    if converter["status"] != "not_available":
        raise AssertionError("14.4 should not claim a validated converter exists")
    if converter["validated_converter_found"] is not False:
        raise AssertionError("validated converter flag must be false")
    joined = "\n".join(converter["missing_prerequisites"])
    for term in ("safetensors-to-GGUF-LoRA converter", "llama.cpp C API backend"):
        if term not in joined:
            raise AssertionError(f"converter missing prerequisite term: {term}")

    tools = payload["local_tool_inventory"]["known_tools"]
    if not any(item["role"] == "metadata_raw_tensor_adpt_manifest" for item in tools):
        raise AssertionError("14.4 must inventory the local safetensors ADPT manifest tool")
    if any(item.get("runtime_compatible_converter") is True for item in tools):
        raise AssertionError("known local tools must not be marked as runtime-compatible converters")


def validate_mlx_option(payload: dict[str, Any]) -> None:
    option = payload["options"]["mlx_direct_backend"]
    if option["status"] != "selected_next_path":
        raise AssertionError(f"MLX direct backend should be selected on this machine: {option}")

    mlx_python = require_declared_external_path(option["external_mlx_python"], "external MLX python")
    versions = option["package_versions"]
    if versions["available"] is not True:
        raise AssertionError("external MLX package probe must be available")
    if versions["mlx"]["installed"] is not True or versions["mlx-lm"]["installed"] is not True:
        raise AssertionError("external MLX venv must include mlx and mlx-lm")

    help_probe = option["generate_help_probe"]
    if help_probe["available"] is not True or help_probe["returncode"] != 0:
        raise AssertionError("mlx_lm.generate help probe must pass")
    for flag in runner.REQUIRED_MLX_GENERATE_FLAGS:
        if help_probe["required_flags"].get(flag) is not True:
            raise AssertionError(f"mlx_lm.generate help missing required flag: {flag}")
    if help_probe["command"] != [str(mlx_python), "-m", "mlx_lm", "generate", "--help"]:
        raise AssertionError("unexpected MLX generate help command")

    base_path = require_external_path(option["local_base_path"], "MLX direct backend base")
    adapter_path = require_external_path(option["adapter_path"], "MLX direct backend adapter")
    adapter_dir = require_external_path(option["adapter_dir"], "MLX direct backend adapter dir")
    if adapter_path.parent != adapter_dir:
        raise AssertionError("adapter_dir should contain the primary adapter")

    command = option["bounded_generate_command_template"]
    if command[:4] != [str(mlx_python), "-m", "mlx_lm", "generate"]:
        raise AssertionError("bounded command must use mlx_lm generate")
    if argv_value(command, "--model") != str(base_path):
        raise AssertionError("bounded command must use the local base path")
    if argv_value(command, "--adapter-path") != str(adapter_dir):
        raise AssertionError("bounded command must use the external adapter dir")
    if argv_value(command, "--max-tokens") != "8":
        raise AssertionError("bounded command must keep max tokens tiny")
    if argv_value(command, "--temp") != "0" or argv_value(command, "--seed") != "1":
        raise AssertionError("bounded command must be deterministic")
    if argv_value(command, "--max-kv-size") != "128":
        raise AssertionError("bounded command must cap KV cache")
    if "--prompt-cache-file" in command:
        raise AssertionError("14.4 selected command must not write a prompt cache")

    env = option["offline_environment"]
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if env.get(key) != "1":
            raise AssertionError(f"{key} must be forced offline")
    require_external_path(env["HF_HOME"], "MLX direct backend HF_HOME")
    require_external_path(env["HF_HUB_CACHE"], "MLX direct backend HF_HUB_CACHE")


def validate_decision(payload: dict[str, Any]) -> None:
    decision = payload["preflight_decision"]
    if decision["status"] != "selected_next_path":
        raise AssertionError("14.4 should select the local MLX direct backend path")
    if decision["selected_option_id"] != "flux_mlx_direct_safetensors_generate_backend":
        raise AssertionError("unexpected selected 14.4 option")
    if decision["decision"] != "use_mlx_direct_safetensors_backend":
        raise AssertionError("unexpected 14.4 decision")
    if decision["blocked_prerequisites"] != []:
        raise AssertionError("selected 14.4 path should not list blocked prerequisites")
    for field in (
        "unsupported_adpt_package_created",
        "runtime_compatible_payload_created",
        "large_artifacts_copied_to_repo",
    ):
        if decision[field] is not False:
            raise AssertionError(f"preflight_decision.{field} must be false")
    if decision["next_implementation_task"] != "14.5 Tiny MLX LoRA Direct Generate Smoke":
        raise AssertionError("unexpected next implementation task")
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight":
        raise AssertionError("unexpected next unblocked task")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "input",
            "local_tool_inventory",
            "options",
            "preflight_decision",
            "safety",
            "next_unblocked_task",
        ),
        "14.4 report",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version mismatch")
    if payload["task_id"] != runner.TASK_ID:
        raise AssertionError("task_id mismatch")
    if payload["report_date"] != runner.REPORT_DATE:
        raise AssertionError("report_date mismatch")
    if payload["policy_doc"] != "docs/tiny-mlx-lora-runtime-compatible-payload-preflight.md":
        raise AssertionError("policy_doc mismatch")
    validate_safety(payload)
    validate_input_binding(payload)
    validate_converter_option(payload)
    validate_mlx_option(payload)
    validate_decision(payload)


def validate_read_only() -> None:
    before = git_status_snapshot()
    payload = load_json(REPORT)
    validate_payload(payload)
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("14.4 validator changed the worktree status")


def main() -> int:
    validate_doc_and_source_markers()
    validate_gate_entry()
    validate_read_only()
    print("tiny MLX LoRA runtime payload preflight validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA runtime payload preflight validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
