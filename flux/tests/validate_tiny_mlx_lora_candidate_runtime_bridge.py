#!/usr/bin/env python3
"""Validate the Phase 14.3 tiny MLX LoRA candidate runtime bridge report."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_candidate_runtime_bridge as bridge_runner
import run_tiny_mlx_lora_training_smoke as training_smoke


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_candidate_runtime_bridge.json"
TRAINING_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_training_smoke.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_mlx_lora_candidate_runtime_bridge.py"
DOC = ROOT / "docs" / "tiny-mlx-lora-candidate-runtime-bridge.md"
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
    path = Path(path_text).resolve()
    training_smoke.require_external_path(path, label)
    return path


def validate_doc_and_source_markers() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.3 Tiny MLX LoRA Candidate Runtime Bridge",
        "14.2 tiny MLX LoRA candidate output",
        "MLX LoRA safetensors",
        "external_gguf_lora",
        "blocked",
        "no retraining",
        "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"14.3 doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.3 Tiny MLX LoRA Candidate Runtime Bridge",
        "tiny_mlx_lora_training_smoke.json",
        "candidate_manifest",
        "read_safetensors_header",
        "external_gguf_lora",
        "runtime_compatible_payload_required",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"14.3 runner missing markers: {missing_markers}")
    forbidden_snippets = (
        "pip install",
        "python -m pip install",
        "curl -L",
        "wget ",
        "snapshot_download(",
        "hf_hub_download(",
        "git clone",
        "subprocess.",
        "mlx_lm",
    )
    present = [snippet for snippet in forbidden_snippets if snippet in text]
    if present:
        raise AssertionError(f"14.3 runner contains forbidden install/download/training marker: {present}")


def validate_gate_entry() -> None:
    required = "validate_tiny_mlx_lora_candidate_runtime_bridge.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.3 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.3 validator")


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
        "system_disk_model_writes_attempted",
        "large_adapter_artifacts_copied_to_repo",
    )
    for field in expected_false:
        if safety.get(field) is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety.get("system_disk_model_write_targets") != []:
        raise AssertionError("system disk model write targets must be empty")


def validate_input_binding(payload: dict[str, Any]) -> dict[str, Any]:
    training_report = load_json(TRAINING_REPORT)
    if payload["input"]["training_report"]["path"] != "benchmarks/tiny_mlx_lora_training_smoke.json":
        raise AssertionError("14.3 must bind to the canonical 14.2 report")
    if payload["input"]["training_report"]["sha256"] != bridge_runner.sha256_file(TRAINING_REPORT):
        raise AssertionError("14.3 report has a stale 14.2 report hash")
    if training_report["task_id"] != training_smoke.TASK_ID or training_report["result"]["status"] != "passed":
        raise AssertionError("canonical 14.2 report is not a passed training smoke")

    candidate_ref = payload["input"]["candidate_manifest"]
    manifest_path = require_external_path(candidate_ref["path"], "14.2 candidate manifest")
    if bridge_runner.sha256_file(manifest_path) != candidate_ref["sha256"]:
        raise AssertionError("14.3 candidate manifest hash mismatch")
    if candidate_ref["sha256"] != training_report["candidate_manifest"]["sha256"]:
        raise AssertionError("14.3 candidate manifest hash differs from 14.2 report")
    if candidate_ref["path"] != training_report["candidate_manifest"]["path"]:
        raise AssertionError("14.3 candidate manifest path differs from 14.2 report")

    manifest = load_json(manifest_path)
    if manifest["manifest_kind"] != "tiny_mlx_lora_candidate_training_manifest":
        raise AssertionError("14.3 input must be the 14.2 tiny MLX candidate manifest")
    if manifest["candidate_id"] != candidate_ref["candidate_id"]:
        raise AssertionError("candidate id mismatch")
    if manifest["source_gated_pack"] != payload["input"]["source_gated_pack"]:
        raise AssertionError("source-gated pack binding mismatch")
    if manifest["base_model"] != payload["input"]["base_model"]:
        raise AssertionError("base model binding mismatch")
    return manifest


def validate_adapter_summary(payload: dict[str, Any], manifest: dict[str, Any]) -> None:
    adapter = payload["input"]["primary_adapter"]
    primary = manifest["output_artifact"]["primary_adapter"]
    adapter_path = require_external_path(adapter["path"], "MLX primary adapter")
    if adapter["path"] != primary["path"]:
        raise AssertionError("primary adapter path mismatch")
    if adapter["sha256"] != primary["sha256"] or bridge_runner.sha256_file(adapter_path) != adapter["sha256"]:
        raise AssertionError("primary adapter hash mismatch")
    if adapter["bytes"] != primary["bytes"] or adapter_path.stat().st_size != adapter["bytes"]:
        raise AssertionError("primary adapter byte size mismatch")

    recomputed = bridge_runner.summarize_safetensors(adapter_path)
    stable_fields = (
        "header_len",
        "header_sha256",
        "tensor_count",
        "tensor_dtypes",
        "tuned_layers",
        "tuned_modules",
        "tensors",
    )
    for field in stable_fields:
        if adapter[field] != recomputed[field]:
            raise AssertionError(f"safetensors summary field mismatch: {field}")
    if adapter["format"] != "safetensors" or adapter["tensor_count"] != 14:
        raise AssertionError("14.3 should inspect the tiny MLX safetensors adapter")
    if adapter["tensor_dtypes"] != ["F32"]:
        raise AssertionError("unexpected MLX adapter tensor dtype")
    if adapter["tuned_layers"] != [35]:
        raise AssertionError(f"unexpected tuned layers: {adapter['tuned_layers']}")

    config = payload["input"]["adapter_config"]
    config_path = require_external_path(config["path"], "MLX adapter config")
    config_payload = load_json(config_path)
    if bridge_runner.sha256_file(config_path) != config["sha256"]:
        raise AssertionError("adapter config hash mismatch")
    if config["rank"] != 8 or config["fine_tune_type"] != "lora":
        raise AssertionError("adapter config must record rank 8 LoRA")
    if config_payload["model"] != manifest["base_model"]["path"]:
        raise AssertionError("adapter config model must match manifest base path")

    summary = payload["adapter_summary"]
    if summary["format"] != "mlx_lora_safetensors":
        raise AssertionError("adapter summary format mismatch")
    if summary["rank"] != config["rank"]:
        raise AssertionError("adapter summary rank mismatch")
    if summary["tensor_count"] != adapter["tensor_count"]:
        raise AssertionError("adapter summary tensor count mismatch")
    if summary["tuned_layers"] != adapter["tuned_layers"]:
        raise AssertionError("adapter summary tuned layers mismatch")


def validate_decision(payload: dict[str, Any], manifest: dict[str, Any]) -> None:
    compat = payload["base_model_compatibility"]
    if compat["train_base_format"] != "mlx_hf_safetensors_snapshot":
        raise AssertionError("14.3 must preserve the MLX/HF train base format")
    if compat["train_base_path"] != manifest["base_model"]["path"]:
        raise AssertionError("base compatibility path mismatch")
    if compat["adapter_base_path"] != manifest["base_model"]["path"]:
        raise AssertionError("adapter base path should match the 14.2 manifest base")
    if compat["runtime_generation_backend"] != "llama.cpp-c-api":
        raise AssertionError("14.3 must evaluate the existing native runtime backend")
    if compat["compatibility_status"] != "not_attachable_without_conversion_or_mlx_backend":
        raise AssertionError("unexpected compatibility decision")

    decision = payload["bridge_decision"]
    if decision["status"] != "blocked":
        raise AssertionError("14.3 must block instead of pretending MLX safetensors can attach")
    if decision["decision"] != "runtime_compatible_payload_required":
        raise AssertionError("unexpected bridge decision")
    if decision["can_reference_mlx_safetensors_directly_in_current_adpt_runtime"] is not False:
        raise AssertionError("current ADPT runtime must not directly reference MLX safetensors")
    if decision["adpt_reference_package_created"] is not False:
        raise AssertionError("14.3 must not create an unsupported ADPT package")
    required_terms = (
        "external_gguf_lora",
        "GGUF base",
        "converter",
        "MLX generation backend",
    )
    joined = "\n".join(decision["missing_prerequisites"])
    missing = [term for term in required_terms if term not in joined]
    if missing:
        raise AssertionError(f"bridge decision missing prerequisite terms: {missing}")
    if decision["next_repair_task"] != "14.4 Tiny MLX LoRA Runtime-Compatible Payload Preflight":
        raise AssertionError("unexpected next repair task")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "input",
            "base_model_compatibility",
            "adapter_summary",
            "bridge_decision",
            "safety",
            "next_unblocked_task",
        ),
        "14.3 report",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version mismatch")
    if payload["task_id"] != bridge_runner.TASK_ID:
        raise AssertionError("task_id mismatch")
    if payload["report_date"] != bridge_runner.REPORT_DATE:
        raise AssertionError("report_date mismatch")
    if payload["policy_doc"] != "docs/tiny-mlx-lora-candidate-runtime-bridge.md":
        raise AssertionError("policy_doc mismatch")
    validate_safety(payload)
    manifest = validate_input_binding(payload)
    validate_adapter_summary(payload, manifest)
    validate_decision(payload, manifest)
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.3 Tiny MLX LoRA Candidate Runtime Bridge":
        raise AssertionError("unexpected next unblocked task")


def validate_read_only() -> None:
    before = git_status_snapshot()
    payload = load_json(REPORT)
    validate_payload(payload)
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("14.3 validator changed the worktree status")


def main() -> int:
    validate_doc_and_source_markers()
    validate_gate_entry()
    validate_read_only()
    print("tiny MLX LoRA candidate runtime bridge validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"tiny MLX LoRA candidate runtime bridge validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
