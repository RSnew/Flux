#!/usr/bin/env python3
"""Validate the Phase 14.1 tiny LoRA training preflight report."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import run_tiny_lora_training_preflight as runner


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_lora_training_preflight.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_lora_training_preflight.py"
DOC = ROOT / "docs" / "tiny-lora-training-preflight.md"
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
    if not any(runner.path_under(path, root) for root in runner.PLAN_ROOTS):
        raise AssertionError(f"{label} must be under an approved 2T plan volume: {path}")
    if runner.is_under_system_disk(path):
        raise AssertionError(f"{label} must not be under the system disk: {path}")
    return path


def validate_doc_and_source_markers() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.1 Tiny LoRA Training Preflight",
        "no package installation",
        "no model or dataset download",
        "source-gated tiny training pack",
        "inference-only GGUF",
        "trainable base format",
        "MLX",
        "PEFT/Transformers",
        "llama.cpp finetune",
        "14.2 Tiny MLX LoRA Training Smoke",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"preflight doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.1 Tiny LoRA Training Preflight",
        "PACK_MANIFEST",
        "validate_pack_payload",
        "mlx_lm.lora",
        "llama-finetune",
        "trainable_base_format",
        "inference_only_gguf_fixtures",
        "packages_installed",
        "model_downloads_attempted",
        "system_disk_model_writes_attempted",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"preflight runner missing markers: {missing_markers}")

    forbidden_snippets = (
        "pip install",
        "python -m pip install",
        "curl -L",
        "wget ",
        "snapshot_download(",
        "hf_hub_download(",
        "git clone",
        "mlx_lm lora --train",
    )
    present = [snippet for snippet in forbidden_snippets if snippet in text]
    if present:
        raise AssertionError(f"preflight runner contains forbidden install/download/train marker: {present}")


def validate_gate_entry() -> None:
    required = "validate_tiny_lora_training_preflight.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.1 preflight validator")
    if required not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.1 preflight validator")


def validate_safety(payload: dict[str, Any]) -> None:
    safety = payload.get("safety")
    if not isinstance(safety, dict):
        raise AssertionError("safety must be an object")
    expected_false = (
        "packages_installed",
        "model_downloads_attempted",
        "dataset_downloads_attempted",
        "network_access_attempted",
        "training_started",
        "large_scale_training_started",
        "system_disk_model_writes_attempted",
    )
    for field in expected_false:
        if safety.get(field) is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety.get("system_disk_model_write_targets") != []:
        raise AssertionError("system disk model write targets must be empty")


def validate_dataset(dataset: dict[str, Any]) -> None:
    require_fields(
        dataset,
        (
            "pack_manifest",
            "source_manifest",
            "source_manifest_sha256",
            "readable",
            "source_gated",
            "hash_stable",
            "tiny",
            "train",
            "eval",
            "total_materialized_bytes",
        ),
        "dataset_input",
    )
    if dataset["pack_manifest"] != "flux/tests/fixtures/training_pipeline/source_gated_pack/tiny_2t_smoke_pack.v1.json":
        raise AssertionError("preflight must use the 13.2 source-gated tiny pack")
    for field in ("readable", "source_gated", "hash_stable", "tiny"):
        if dataset[field] is not True:
            raise AssertionError(f"dataset_input.{field} must be true")
    if dataset["train"]["row_count"] != 4 or dataset["eval"]["row_count"] != 4:
        raise AssertionError("expected 4 train rows and 4 eval rows from the 13.2 pack")
    if dataset["total_materialized_bytes"] != 1474:
        raise AssertionError("13.2 tiny pack byte total drifted")
    if not dataset["train"]["sha256"].startswith("sha256:"):
        raise AssertionError("train pack hash must be sha256-prefixed")


def validate_backends(backends: dict[str, Any]) -> None:
    mlx = backends.get("mlx_external_venv")
    if not isinstance(mlx, dict) or mlx.get("available") is not True:
        raise AssertionError(f"external MLX backend should be available on this machine: {mlx}")
    require_external_path(mlx["path"], "MLX venv")
    if not mlx["packages"]["mlx"]["installed"] or not mlx["packages"]["mlx-lm"]["installed"]:
        raise AssertionError("external MLX backend must record mlx and mlx-lm versions")
    for flag in runner.REQUIRED_MLX_HELP_FLAGS:
        if mlx["help_flags"].get(flag) is not True:
            raise AssertionError(f"MLX LoRA help missing flag {flag}")

    peft = backends.get("peft_transformers_active_python")
    if not isinstance(peft, dict):
        raise AssertionError("missing PEFT/Transformers backend record")
    for package in ("peft", "datasets", "accelerate"):
        if package not in peft.get("missing", []):
            raise AssertionError(f"active Python PEFT backend should record missing {package}")

    llama = backends.get("llamacpp_finetune")
    if not isinstance(llama, dict) or llama.get("available") is not True:
        raise AssertionError("llama.cpp finetune tool should be detected")
    if llama.get("selected_for_next_training") is not False:
        raise AssertionError("llama.cpp finetune must not be selected for this preflight")


def validate_model_inventory(inventory: dict[str, Any]) -> None:
    roots = inventory.get("scan_roots")
    if not isinstance(roots, list) or len(roots) != 2:
        raise AssertionError("preflight must scan both 2T plan roots")
    for root in roots:
        require_external_path(root["path"], "scan root")
        if root.get("exists") is not True or root.get("under_system_disk") is not False:
            raise AssertionError(f"invalid scan root record: {root}")

    trainable = inventory.get("trainable_base_candidates")
    if not isinstance(trainable, list) or not trainable:
        raise AssertionError("expected at least one trainable base format candidate")
    selected = trainable[0]
    require_external_path(selected["path"], "trainable base candidate")
    if selected.get("format") != "mlx_hf_safetensors_snapshot":
        raise AssertionError("selected trainable base must be the local MLX/HF safetensors snapshot")
    if selected.get("trainable_base_format") is not True or selected.get("inference_only") is not False:
        raise AssertionError("trainable base candidate classification is wrong")
    if not selected.get("weight_files") or selected.get("total_weight_bytes", 0) <= 0:
        raise AssertionError("trainable base candidate must list local weights")
    if selected.get("model_type") != "qwen2":
        raise AssertionError("expected local Qwen2 MLX/HF snapshot")

    gguf = inventory.get("inference_only_gguf_fixtures")
    if not isinstance(gguf, list) or len(gguf) < 2:
        raise AssertionError("expected inference-only GGUF base and LoRA fixtures")
    gguf_source_ids = {item.get("source_id") for item in gguf}
    if "runtime-tinyllama-base-gguf" not in gguf_source_ids:
        raise AssertionError("TinyLlama GGUF base must be identified as runtime-only")
    for item in gguf:
        if item.get("trainable_base_format") is not False or item.get("inference_only") is not True:
            raise AssertionError(f"GGUF fixture classification is wrong: {item}")
        if item.get("trainable_in_source_manifest") is not False:
            raise AssertionError("GGUF runtime fixture must not be trainable in the source manifest")


def validate_historical_artifacts(payload: dict[str, Any]) -> None:
    historical = payload.get("historical_adapter_training_artifacts")
    if not isinstance(historical, dict):
        raise AssertionError("historical adapter artifact record missing")
    require_external_path(historical["root"], "historical LoRA root")
    if historical.get("adapter_safetensors_count") != 30:
        raise AssertionError("historical safetensors count must match the 13.1 inventory")
    if historical.get("adapter_config_count") != 7:
        raise AssertionError("historical adapter_config count must match the 13.1 inventory")
    if historical.get("trainable_for_14_1") is not False:
        raise AssertionError("historical artifacts must remain inventory-only")
    if len(historical.get("experiments", [])) != 7:
        raise AssertionError("expected seven historical MLX experiment summaries")


def validate_decision(payload: dict[str, Any]) -> None:
    decision = payload.get("decision")
    if not isinstance(decision, dict):
        raise AssertionError("decision must be an object")
    if decision.get("status") != "selected_next_path":
        raise AssertionError(f"preflight should select the MLX next path, got {decision}")
    if decision.get("can_train_without_install_or_download") is not True:
        raise AssertionError("selected path must require no install or download")
    if decision.get("blocked_prerequisites") != []:
        raise AssertionError("selected path should have no blocked prerequisites")
    if decision.get("next_unblocked_task") != "14.2 Tiny MLX LoRA Training Smoke":
        raise AssertionError("unexpected next unblocked task")

    require_external_path(decision["base_model_path"], "selected base model")
    require_external_path(decision["output_root"], "selected output root")
    require_external_path(decision["adapter_output_dir"], "selected adapter output dir")
    materialization = decision.get("dataset_materialization")
    if not isinstance(materialization, dict):
        raise AssertionError("decision must include dataset materialization plan")
    require_external_path(materialization["target_data_dir"], "MLX data target")
    if "source_gated_pack/train.jsonl" not in materialization["source_pack_train"]:
        raise AssertionError("materialization must derive train data from the source-gated pack")

    command = decision.get("command_template")
    if not isinstance(command, list) or "--train" not in command:
        raise AssertionError("selected command template must be a bounded MLX training command")
    if decision["base_model_path"] not in command:
        raise AssertionError("selected command must use the local trainable base path")
    if "mlx-community/Qwen2.5-3B-Instruct-4bit" in command:
        raise AssertionError("selected command must use a local path, not a remote model id")
    for value in ("1", "128"):
        if value not in command:
            raise AssertionError(f"selected command missing bounded value {value}")
    env = decision.get("environment_template")
    if env.get("HF_HUB_OFFLINE") != "1" or env.get("HF_DATASETS_OFFLINE") != "1":
        raise AssertionError("selected path must force offline HF settings")


def validate_reproducible_report(payload: dict[str, Any]) -> None:
    rebuilt = runner.build_preflight_report()
    if rebuilt != payload:
        raise AssertionError("preflight report is not reproducible from the current machine state")

    before = git_status_snapshot()
    with tempfile.NamedTemporaryFile(prefix="flux-14-1-preflight.", suffix=".json", delete=False) as handle:
        temp_path = Path(handle.name)
    try:
        check_output(["python3", str(RUNNER), "--output", str(temp_path)])
        replay = load_json(temp_path)
        if replay != payload:
            raise AssertionError("preflight CLI replay differs from checked-in report")
        after = git_status_snapshot()
        if after != before:
            raise AssertionError("preflight CLI replay changed the worktree status")
    finally:
        temp_path.unlink(missing_ok=True)


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "safety",
            "training_backends",
            "dataset_input",
            "model_inventory",
            "historical_adapter_training_artifacts",
            "training_scripts",
            "decision",
        ),
        "preflight report",
    )
    if payload["task_id"] != "14.1 Tiny LoRA Training Preflight":
        raise AssertionError("task_id mismatch")
    if payload["report_date"] != runner.REPORT_DATE:
        raise AssertionError("report date must be stable")
    validate_safety(payload)
    validate_dataset(payload["dataset_input"])
    validate_backends(payload["training_backends"])
    validate_model_inventory(payload["model_inventory"])
    validate_historical_artifacts(payload)
    validate_decision(payload)
    scripts = payload.get("training_scripts")
    if not isinstance(scripts, list) or not any(item["role"] == "historical_guarded_mlx_lora_runner" for item in scripts):
        raise AssertionError("preflight must inventory existing MLX LoRA training scripts")


def main() -> int:
    validate_doc_and_source_markers()
    validate_gate_entry()
    payload = load_json(REPORT)
    validate_payload(payload)
    validate_reproducible_report(payload)
    print("tiny LoRA training preflight validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"tiny LoRA training preflight validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
