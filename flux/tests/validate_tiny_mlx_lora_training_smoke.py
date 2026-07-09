#!/usr/bin/env python3
"""Validate the Phase 14.2 tiny MLX LoRA training smoke artifacts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import run_tiny_mlx_lora_training_smoke as runner
from validate_source_gated_training_pack import (
    PACK_MANIFEST,
    SOURCE_MANIFEST,
    load_json as load_pack_json,
    resolve_path,
    sha256_file as sha256_prefixed_file,
    validate_pack_payload,
)
from validate_training_data_source_manifest import validate_manifest_payload


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_training_smoke.json"
PREFLIGHT = ROOT / "benchmarks" / "tiny_lora_training_preflight.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_mlx_lora_training_smoke.py"
DOC = ROOT / "docs" / "tiny-mlx-lora-training-smoke.md"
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


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    return rows


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing field: {missing[0]}")


def require_external_path(path_text: str, label: str) -> Path:
    path = Path(path_text).resolve()
    if not any(runner.path_under(path, root) for root in runner.PLAN_ROOTS):
        raise AssertionError(f"{label} must be under an approved 2T plan volume: {path}")
    if runner.is_under_system_disk(path):
        raise AssertionError(f"{label} must not be under the system disk: {path}")
    return path


def sha256_file(path: Path) -> str:
    return f"sha256:{runner.sha256_file(path)}"


def validate_doc_and_source_markers() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.2 Tiny MLX LoRA Training Smoke",
        "canonical preflight",
        "source-gated tiny training pack",
        "offline Hugging Face",
        "external run root",
        "inference-only GGUF",
        "candidate training manifest",
        "14.3 Tiny MLX LoRA Candidate Runtime Bridge",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"14.2 doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.2 Tiny MLX LoRA Training Smoke",
        "tiny_lora_training_preflight.json",
        "validate_pack_payload",
        "HF_HUB_OFFLINE",
        "HF_DATASETS_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "inference_only_gguf_used_as_trainable_base",
        "candidate_training_manifest.json",
        "--iters",
        "--max-seq-length",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"14.2 runner missing markers: {missing_markers}")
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
        raise AssertionError(f"14.2 runner contains forbidden install/download/remote-model marker: {present}")


def validate_gate_entry() -> None:
    required = "validate_tiny_mlx_lora_training_smoke.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.2 validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.2 validator")


def validate_safety(payload: dict[str, Any]) -> None:
    safety = payload.get("safety")
    if not isinstance(safety, dict):
        raise AssertionError("safety must be an object")
    expected_false = (
        "packages_installed",
        "model_downloads_attempted",
        "dataset_downloads_attempted",
        "network_access_attempted",
        "inference_only_gguf_used_as_trainable_base",
        "system_disk_model_writes_attempted",
        "large_scale_training_started",
    )
    for field in expected_false:
        if safety.get(field) is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety.get("system_disk_model_write_targets") != []:
        raise AssertionError("system disk model write targets must be empty")


def validate_preflight_binding(payload: dict[str, Any]) -> dict[str, Any]:
    preflight = load_json(PREFLIGHT)
    decision = preflight["decision"]
    report_preflight = payload["preflight_report"]
    if report_preflight["path"] != "benchmarks/tiny_lora_training_preflight.json":
        raise AssertionError("14.2 report must bind to the canonical 14.1 preflight report")
    if report_preflight["sha256"] != sha256_file(PREFLIGHT):
        raise AssertionError("14.2 preflight report hash is stale")
    if report_preflight["selected_path_id"] != decision["selected_path_id"]:
        raise AssertionError("14.2 selected_path_id differs from 14.1")
    if decision["blocked_prerequisites"] != []:
        raise AssertionError("14.2 should not be complete when 14.1 reports blocked prerequisites")
    return decision


def validate_source_pack() -> dict[str, Any]:
    source_manifest = load_pack_json(SOURCE_MANIFEST)
    source_by_id = validate_manifest_payload(source_manifest, require_current_inventory=True)
    pack = load_pack_json(PACK_MANIFEST)
    validate_pack_payload(pack, source_by_id)
    return pack


def validate_dataset_materialization(payload: dict[str, Any], pack: dict[str, Any]) -> None:
    data = payload.get("dataset_materialization")
    if not isinstance(data, dict):
        raise AssertionError("dataset_materialization must be an object")
    if data["source_pack_manifest"] != "flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json":
        raise AssertionError("14.2 data must derive from the 13.2 source-gated tiny pack")
    if data["source_pack_sha256"] != sha256_prefixed_file(PACK_MANIFEST):
        raise AssertionError("source-gated pack manifest hash is stale")
    manifest_path = require_external_path(data["path"], "MLX data manifest")
    if sha256_file(manifest_path) != data["sha256"]:
        raise AssertionError("MLX data manifest hash mismatch")

    splits = data["splits"]
    train_path = require_external_path(splits["train"]["path"], "MLX train split")
    valid_path = require_external_path(splits["valid"]["path"], "MLX valid split")
    test_path = require_external_path(splits["test"]["path"], "MLX test split")
    for split_name, path in (("train", train_path), ("valid", valid_path), ("test", test_path)):
        if sha256_file(path) != splits[split_name]["sha256"]:
            raise AssertionError(f"{split_name} split hash mismatch")
        if splits[split_name]["row_count"] != 4:
            raise AssertionError(f"{split_name} split must contain four tiny rows")

    source_train = load_jsonl(resolve_path(pack["train"]["path"]))
    source_eval = load_jsonl(resolve_path(pack["eval"]["path"]))
    train_rows = load_jsonl(train_path)
    valid_rows = load_jsonl(valid_path)
    test_rows = load_jsonl(test_path)

    for entry, source, target in zip(pack["train"]["rows"], source_train, train_rows):
        expected = {
            "completion": source["response"],
            "domain": source["domain"],
            "prompt": source["prompt"],
            "row_id": entry["row_id"],
            "source_id": source["source_id"],
            "source_pack_split": "train",
        }
        if target != expected:
            raise AssertionError(f"train row did not derive exactly from source-gated pack: {target}")

    for label, rows in (("valid", valid_rows), ("test", test_rows)):
        for entry, source, target in zip(pack["eval"]["rows"], source_eval, rows):
            expected = {
                "completion": source["expected"],
                "domain": source["domain"],
                "prompt": source["input"],
                "row_id": entry["row_id"],
                "source_id": source["source_id"],
                "source_pack_split": "eval",
            }
            if target != expected:
                raise AssertionError(f"{label} row did not derive exactly from source-gated eval pack: {target}")


def validate_command_and_environment(payload: dict[str, Any], decision: dict[str, Any]) -> None:
    command = payload["command"]["argv"]
    if command != decision["command_template"]:
        raise AssertionError("14.2 must run the command selected by the 14.1 preflight")
    if payload["command"]["returncode"] != 0 or payload["command"]["timed_out"] is not False:
        raise AssertionError(f"14.2 training command did not complete cleanly: {payload['command']}")
    if payload["result"]["status"] != "passed":
        raise AssertionError("14.2 report result must be passed")
    for flag, expected in runner.REQUIRED_BOUNDS.items():
        if runner.argv_value(command, flag) != expected:
            raise AssertionError(f"training command must keep {flag}={expected}")
    model_path = require_external_path(runner.argv_value(command, "--model") or "", "training base model")
    if model_path.suffix == ".gguf":
        raise AssertionError("14.2 must not use inference-only GGUF as a trainable base")
    if str(model_path) != decision["base_model_path"]:
        raise AssertionError("training command base path differs from 14.1 decision")
    require_external_path(runner.argv_value(command, "--data") or "", "training data dir")
    require_external_path(runner.argv_value(command, "--adapter-path") or "", "adapter output dir")
    if "mlx-community/Qwen2.5-3B-Instruct-4bit" in command:
        raise AssertionError("training command must use the local base snapshot path, not a remote model id")

    env = payload["offline_environment"]
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if env.get(key) != "1":
            raise AssertionError(f"{key} must be forced offline")
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE"):
        require_external_path(env[key], key)


def validate_adapter_artifacts(payload: dict[str, Any]) -> None:
    artifacts = payload["artifacts"]
    adapter_dir = require_external_path(artifacts["adapter_dir"], "adapter dir")
    files = artifacts["adapter_files"]
    if not isinstance(files, list) or not files:
        raise AssertionError("adapter files must be recorded")
    by_name = {Path(item["path"]).name: item for item in files}
    for name in ("adapter_config.json", "adapters.safetensors", "0000001_adapters.safetensors"):
        if name not in by_name:
            raise AssertionError(f"missing adapter output file {name}")
        path = require_external_path(by_name[name]["path"], name)
        if not runner.path_under(path, adapter_dir):
            raise AssertionError(f"{name} must stay under the adapter dir")
        if sha256_file(path) != by_name[name]["sha256"]:
            raise AssertionError(f"{name} hash mismatch")
        if by_name[name]["bytes"] <= 0:
            raise AssertionError(f"{name} must not be empty")

    config = artifacts["adapter_config"]
    if not isinstance(config, dict):
        raise AssertionError("adapter_config must be captured")
    expected_config = {
        "fine_tune_type": "lora",
        "iters": 1,
        "batch_size": 1,
        "max_seq_length": 128,
        "num_layers": 1,
        "save_every": 1,
        "mask_prompt": True,
        "train": True,
    }
    for key, expected in expected_config.items():
        if config.get(key) != expected:
            raise AssertionError(f"adapter_config.{key} expected {expected!r}, got {config.get(key)!r}")
    if config.get("model", "").endswith(".gguf") or "mlx-community/Qwen2.5-3B-Instruct-4bit" == config.get("model"):
        raise AssertionError("adapter_config must record the local trainable base path")
    require_external_path(config["model"], "adapter_config model")
    lora = config.get("lora_parameters")
    if not isinstance(lora, dict) or lora.get("rank") != 8:
        raise AssertionError("adapter_config must record the default MLX LoRA rank")

    log = artifacts["log_file"]
    log_path = require_external_path(log["path"], "training log")
    if sha256_file(log_path) != log["sha256"]:
        raise AssertionError("training log hash mismatch")
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    for term in ("Starting training", "Iter 1:", "Saved final weights"):
        if term not in log_text:
            raise AssertionError(f"training log missing term {term!r}")


def validate_candidate_manifest(payload: dict[str, Any]) -> None:
    manifest_ref = payload["candidate_manifest"]
    manifest_path = require_external_path(manifest_ref["path"], "candidate manifest")
    if sha256_file(manifest_path) != manifest_ref["sha256"]:
        raise AssertionError("candidate manifest hash mismatch")
    manifest = load_json(manifest_path)
    require_fields(
        manifest,
        (
            "schema_version",
            "manifest_kind",
            "task_id",
            "candidate_id",
            "run_id",
            "status",
            "preflight_report",
            "source_gated_pack",
            "base_model",
            "dataset",
            "train_config",
            "command",
            "offline_environment",
            "output_artifact",
        ),
        "candidate manifest",
    )
    if manifest["manifest_kind"] != "tiny_mlx_lora_candidate_training_manifest":
        raise AssertionError("candidate manifest kind mismatch")
    if manifest["task_id"] != runner.TASK_ID or manifest["status"] != "candidate":
        raise AssertionError("candidate manifest must record a completed 14.2 candidate")
    if manifest["preflight_report"]["sha256"] != payload["preflight_report"]["sha256"]:
        raise AssertionError("candidate manifest preflight hash mismatch")
    if manifest["source_gated_pack"]["train_sha256"] != payload["source_gated_pack"]["train_sha256"]:
        raise AssertionError("candidate manifest source pack hash mismatch")
    if manifest["command"] != payload["command"]["argv"]:
        raise AssertionError("candidate manifest command differs from report")
    primary = manifest["output_artifact"]["primary_adapter"]
    if not isinstance(primary, dict) or Path(primary["path"]).name != "adapters.safetensors":
        raise AssertionError("candidate manifest must identify the primary adapter")
    require_external_path(primary["path"], "primary adapter")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "preflight_report",
            "safety",
            "training_backend",
            "base_model",
            "source_gated_pack",
            "dataset_materialization",
            "command",
            "offline_environment",
            "bounded_training",
            "result",
            "artifacts",
            "candidate_manifest",
            "next_unblocked_task",
        ),
        "14.2 report",
    )
    if payload["task_id"] != runner.TASK_ID:
        raise AssertionError("task_id mismatch")
    if payload["report_date"] != runner.REPORT_DATE:
        raise AssertionError("report date mismatch")
    validate_safety(payload)
    decision = validate_preflight_binding(payload)
    pack = validate_source_pack()
    validate_dataset_materialization(payload, pack)
    validate_command_and_environment(payload, decision)
    validate_adapter_artifacts(payload)
    validate_candidate_manifest(payload)
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.2 Tiny MLX LoRA Training Smoke":
        raise AssertionError("unexpected next unblocked task")


def validate_read_only() -> None:
    before = git_status_snapshot()
    payload = load_json(REPORT)
    validate_payload(payload)
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("14.2 validator changed the worktree status")


def main() -> int:
    validate_doc_and_source_markers()
    validate_gate_entry()
    validate_read_only()
    print("tiny MLX LoRA training smoke validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"tiny MLX LoRA training smoke validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
