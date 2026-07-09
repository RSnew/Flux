#!/usr/bin/env python3
"""Validate the Phase 14.6 Flux MLX direct generate backend adapter."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_tiny_mlx_lora_direct_generate_smoke as direct_runner
import run_tiny_mlx_lora_flux_backend_adapter as runner
import validate_tiny_mlx_lora_direct_generate_smoke as direct_validator


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_flux_backend_adapter.json"
DIRECT_REPORT = ROOT / "benchmarks" / "tiny_mlx_lora_direct_generate_smoke.json"
RUNNER = ROOT / "flux" / "tests" / "run_tiny_mlx_lora_flux_backend_adapter.py"
DOC = ROOT / "docs" / "tiny-mlx-lora-flux-backend-adapter.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def check_output(args: list[str]) -> str:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.check_output(args, cwd=ROOT, env=env, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing field: {missing[0]}")


def require_adapter_runtime_path(path_text: str, label: str, *, must_exist: bool = True) -> Path:
    path = adpt_v1.validate_approved_adapter_runtime_path(
        path_text,
        label=label,
        operation="Model.generate",
        backend=adpt_v1.FLUX_MLX_DIRECT_BACKEND,
        must_exist=must_exist,
    )
    if must_exist and not path.exists():
        raise AssertionError(f"{label} does not exist: {path}")
    return path


def validate_doc_source_and_gate() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "14.6 Flux MLX Direct Generate Backend Adapter",
        "14.5 direct-generate smoke report",
        "backend=\"flux-mlx-direct\"",
        "Model.open -> attach_adapter -> generate -> detach_adapter",
        "process-backed MLX bridge",
        "--max-tokens 8",
        "--temp 0",
        "--seed 1",
        "--max-kv-size 128",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"14.6 doc missing terms: {missing}")

    text = RUNNER.read_text(encoding="utf-8")
    required_markers = (
        "14.6 Flux MLX Direct Generate Backend Adapter",
        "tiny_mlx_lora_direct_generate_smoke.json",
        "FLUX_MLX_DIRECT_BACKEND",
        "MLXDirectAdapter",
        "Model.open",
        "attach_adapter",
        "generate",
        "detach_adapter",
        "flux_mlx_backend_run_manifest.json",
    )
    missing_markers = [marker for marker in required_markers if marker not in text]
    if missing_markers:
        raise AssertionError(f"14.6 runner missing markers: {missing_markers}")
    forbidden = (
        "pip install",
        "python -m pip install",
        "curl -L",
        "wget ",
        "snapshot_download(",
        "hf_hub_download(",
        "git clone",
    )
    present = [snippet for snippet in forbidden if snippet in text]
    if present:
        raise AssertionError(f"14.6 runner contains forbidden install/download marker: {present}")

    required_validator = "validate_tiny_mlx_lora_flux_backend_adapter.py"
    if required_validator not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 14.6 validator")
    if required_validator not in GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 14.6 validator")


def validate_input_binding(payload: dict[str, Any]) -> dict[str, Any]:
    direct = load_json(DIRECT_REPORT)
    direct_validator.validate_payload(direct)
    ref = payload["input"]["direct_generate_report"]
    if ref["path"] != "benchmarks/tiny_mlx_lora_direct_generate_smoke.json":
        raise AssertionError("14.6 must bind to the canonical 14.5 report")
    if ref["sha256"] != runner.sha256_prefixed(DIRECT_REPORT):
        raise AssertionError("14.6 direct-generate input hash is stale")
    if ref["task_id"] != direct_runner.TASK_ID or direct["task_id"] != direct_runner.TASK_ID:
        raise AssertionError("14.6 input is not the 14.5 direct-generate report")
    if direct["result"]["status"] != "passed":
        raise AssertionError("14.6 requires a passed 14.5 report")

    if payload["input"]["base_model"] != direct["input"]["base_model"]:
        raise AssertionError("14.6 base model binding differs from 14.5")
    if payload["input"]["primary_adapter"] != direct["input"]["primary_adapter"]:
        raise AssertionError("14.6 adapter binding differs from 14.5")
    if payload["input"]["adapter_config"] != direct["input"]["adapter_config"]:
        raise AssertionError("14.6 adapter config binding differs from 14.5")
    require_adapter_runtime_path(payload["input"]["base_model"]["path"], "14.1 MLX base")
    require_adapter_runtime_path(payload["input"]["primary_adapter"]["path"], "14.2 MLX adapter")
    require_adapter_runtime_path(payload["input"]["adapter_config"]["path"], "14.2 MLX adapter config")
    return direct


def validate_model_api(payload: dict[str, Any], direct: dict[str, Any]) -> None:
    backend = payload["backend_adapter"]
    if backend["backend"] != adpt_v1.FLUX_MLX_DIRECT_BACKEND:
        raise AssertionError("14.6 backend id mismatch")
    if backend["backend_id"] != "mlx_lm.generate":
        raise AssertionError("14.6 backend process command mismatch")
    if backend["process_backend"] is not True or backend["native_generate_enabled"] is not False:
        raise AssertionError("14.6 must be a process-backed MLX bridge, not native C API")
    if backend["preserves_model_api_envelope"] is not True:
        raise AssertionError("14.6 must preserve the Model API envelope")

    model_api = payload["model_api"]
    require_fields(model_api, ("open", "attach", "generate", "detach", "adapter_close"), "model_api")
    if model_api["open"]["backend"] != adpt_v1.FLUX_MLX_DIRECT_BACKEND:
        raise AssertionError("Model.open backend mismatch")
    adpt_v1.validate_runtime_success_response(model_api["attach"])
    adpt_v1.validate_runtime_generate_response(model_api["generate"])
    adpt_v1.validate_runtime_success_response(model_api["detach"])
    if model_api["detach"]["attached_adapters"] != []:
        raise AssertionError("14.6 detach must leave no attached adapters")
    if model_api["adapter_close"]["backend"] != adpt_v1.FLUX_MLX_DIRECT_BACKEND:
        raise AssertionError("14.6 adapter close backend mismatch")

    generate = model_api["generate"]
    if generate["backend"] != adpt_v1.FLUX_MLX_DIRECT_BACKEND:
        raise AssertionError("14.6 generate backend mismatch")
    if "mlx_lm" not in generate:
        raise AssertionError("14.6 generate response must include mlx_lm detail")
    if "llama_cpp_cli" in generate or "llama_cpp_c_api" in generate:
        raise AssertionError("14.6 must not use llama.cpp details or fallback")
    detail = generate["mlx_lm"]
    if detail["command"] != direct["command"]["argv"]:
        raise AssertionError("14.6 backend command must exactly match the 14.5 direct command")
    if detail["process_backend"] is not True or detail["native_generate_enabled"] is not False:
        raise AssertionError("14.6 mlx_lm detail must identify a process backend")
    if detail["returncode"] != 0 or detail["timed_out"] is not False:
        raise AssertionError("14.6 MLX backend generate did not complete cleanly")
    if not generate["text"].strip() or generate["text"] != detail["generated_text"]:
        raise AssertionError("14.6 generated text mismatch")


def validate_command_and_environment(payload: dict[str, Any], direct: dict[str, Any]) -> None:
    command = payload["command_construction"]["command"]
    if command != direct["command"]["argv"]:
        raise AssertionError("14.6 command construction must match 14.5")
    if payload["command_construction"]["matches_14_5_command"] is not True:
        raise AssertionError("14.6 must record command match")
    if payload["command_construction"]["bounded_generation"] is not True:
        raise AssertionError("14.6 must record bounded generation")
    for flag, expected in direct_runner.REQUIRED_BOUNDS.items():
        if direct_runner.argv_value(command, flag) != expected:
            raise AssertionError(f"14.6 command must keep {flag}={expected}")
    if "--verbose" not in command or direct_runner.argv_value(command, "--verbose") != "False":
        raise AssertionError("14.6 must preserve the 14.5 --verbose False setting")
    if "--train" in command or "--prompt-cache-file" in command:
        raise AssertionError("14.6 command must not train or write prompt cache")
    adpt_v1.validate_declared_adapter_runtime_path(
        command[0],
        label="14.6 MLX Python",
        operation="Model.generate",
        backend=adpt_v1.FLUX_MLX_DIRECT_BACKEND,
        must_exist=True,
    )
    require_adapter_runtime_path(direct_runner.argv_value(command, "--model") or "", "14.6 model")
    require_adapter_runtime_path(direct_runner.argv_value(command, "--adapter-path") or "", "14.6 adapter dir")

    env = payload["model_api"]["generate"]["mlx_lm"]["environment"]
    for key in ("HF_HUB_OFFLINE", "HF_DATASETS_OFFLINE", "TRANSFORMERS_OFFLINE"):
        if env[key] != "1":
            raise AssertionError(f"{key} must be forced offline")
    for key in ("HF_HOME", "HF_HUB_CACHE", "TRANSFORMERS_CACHE", "XDG_CACHE_HOME", "TMPDIR", "HOME"):
        require_adapter_runtime_path(env[key], key)


def validate_artifacts_metrics_and_safety(payload: dict[str, Any]) -> None:
    artifacts = payload["artifacts"]
    run_root = require_adapter_runtime_path(artifacts["external_run_root"], "14.6 run root")
    manifest_path = require_adapter_runtime_path(artifacts["run_manifest"]["path"], "14.6 run manifest")
    if not direct_runner.path_under(manifest_path, run_root):
        raise AssertionError("14.6 run manifest must stay under run root")
    if runner.sha256_prefixed(manifest_path) != artifacts["run_manifest"]["sha256"]:
        raise AssertionError("14.6 run manifest hash mismatch")
    manifest = load_json(manifest_path)
    if manifest["manifest_kind"] != "flux_mlx_direct_backend_runtime_run":
        raise AssertionError("14.6 run manifest kind mismatch")
    if manifest["model_api"]["generate"] != payload["model_api"]["generate"]:
        raise AssertionError("14.6 manifest generate response differs from report")

    log = artifacts["log_file"]
    log_path = require_adapter_runtime_path(log["path"], "14.6 MLX backend log")
    if not direct_runner.path_under(log_path, run_root):
        raise AssertionError("14.6 log must stay under run root")
    if f"sha256:{adpt_v1.sha256_file(log_path)}" != log["sha256"]:
        raise AssertionError("14.6 log hash mismatch")
    if log["bytes"] <= 0:
        raise AssertionError("14.6 log must be non-empty")

    if payload["result"]["status"] != "passed":
        raise AssertionError(f"14.6 backend adapter did not pass: {payload['result']}")
    if payload["result"]["failure_report"] is not None:
        raise AssertionError("14.6 passed report must not contain a failure report")
    adpt_v1.validate_benchmark_v1_record(payload["benchmark"])
    if payload["benchmark"]["backend"] != adpt_v1.FLUX_MLX_DIRECT_BACKEND:
        raise AssertionError("14.6 benchmark backend mismatch")
    if payload["benchmark"]["ok"] is not True:
        raise AssertionError("14.6 benchmark must be ok")

    safety = payload["safety"]
    for field in (
        "training_rerun",
        "packages_installed",
        "model_downloads_attempted",
        "dataset_downloads_attempted",
        "network_access_attempted",
        "adapter_payload_converted",
        "gguf_payload_created",
        "large_adapter_artifacts_copied_to_repo",
        "system_disk_model_writes_attempted",
    ):
        if safety[field] is not False:
            raise AssertionError(f"safety.{field} must be false")
    if safety["system_disk_model_write_targets"] != []:
        raise AssertionError("14.6 system disk model write targets must be empty")
    if safety["uses_existing_14_2_adapter"] is not True or safety["uses_existing_14_1_base"] is not True:
        raise AssertionError("14.6 must use the existing 14.1 base and 14.2 adapter")


def validate_direct_model_api_construction(payload: dict[str, Any], direct: dict[str, Any]) -> None:
    before = git_status_snapshot()
    adapter = runner.adapter_from_direct_report(direct)
    model = adpt_v1.Model.open(
        direct["generation_backend"]["local_base_path"],
        base_model_id=direct["input"]["base_model"]["model_id_hint"],
        backend=adpt_v1.FLUX_MLX_DIRECT_BACKEND,
    )
    attach = model.attach_adapter(adapter, scale=1.0)
    adpt_v1.validate_runtime_success_response(attach)
    prompt = runner.argv_value(direct["command"]["argv"], "--prompt")
    command_request = model.build_flux_mlx_direct_command(
        prompt,
        max_tokens=8,
        timeout=900,
        temperature=0.0,
        seed=1,
        max_kv_size=128,
    )
    if command_request["command"] != payload["command_construction"]["command"]:
        raise AssertionError("direct 14.6 command construction mismatch")
    detach = model.detach_adapter(adapter.adapter_id)
    adpt_v1.validate_runtime_success_response(detach)
    if detach["attached_adapters"] != []:
        raise AssertionError("direct construction detach must leave no adapters")
    adapter.close()
    after = git_status_snapshot()
    if before != after:
        raise AssertionError("14.6 direct construction validation changed the worktree")


def validate_temp_runner_replay(payload: dict[str, Any]) -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-mlx-direct-backend-") as temp_dir:
        output = Path(temp_dir) / "report.json"
        subprocess.check_call(
            [
                sys.executable,
                str(RUNNER),
                "--output",
                str(output),
                "--timeout-seconds",
                str(int(payload["command_construction"]["timeout_seconds"])),
            ],
            cwd=ROOT,
            env=env,
        )
        replay = load_json(output)
        if replay["result"]["status"] != "passed":
            raise AssertionError("14.6 temporary runner replay did not pass")
        if replay["model_api"]["generate"] != payload["model_api"]["generate"]:
            raise AssertionError("14.6 temporary replay should reuse the existing generate manifest")
    after = git_status_snapshot()
    if before != after:
        raise AssertionError("14.6 temporary runner replay changed the worktree status")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "report_date",
            "policy_doc",
            "input",
            "backend_adapter",
            "command_construction",
            "model_api",
            "metrics",
            "benchmark",
            "artifacts",
            "result",
            "safety",
            "next_unblocked_task",
        ),
        "14.6 report",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("14.6 schema_version mismatch")
    if payload["task_id"] != runner.TASK_ID:
        raise AssertionError("14.6 task_id mismatch")
    if payload["report_date"] != runner.REPORT_DATE:
        raise AssertionError("14.6 report date mismatch")
    if payload["policy_doc"] != "docs/tiny-mlx-lora-flux-backend-adapter.md":
        raise AssertionError("14.6 policy doc mismatch")
    direct = validate_input_binding(payload)
    validate_model_api(payload, direct)
    validate_command_and_environment(payload, direct)
    validate_artifacts_metrics_and_safety(payload)
    validate_direct_model_api_construction(payload, direct)
    if payload["next_unblocked_task"] != "run the read-only test agent for 14.6 Flux MLX Direct Generate Backend Adapter":
        raise AssertionError("14.6 next unblocked task mismatch")


def main() -> int:
    if adpt_v1.FLUX_MLX_DIRECT_BACKEND != "flux-mlx-direct":
        raise AssertionError("Flux MLX backend constant mismatch")
    if "mlx_lm" not in adpt_v1.RUNTIME_GENERATE_RESPONSE_OPTIONAL_FIELDS:
        raise AssertionError("runtime generate validator must allow mlx_lm detail")
    validate_doc_source_and_gate()
    payload = load_json(REPORT)
    validate_payload(payload)
    validate_temp_runner_replay(payload)
    print("tiny MLX LoRA Flux backend adapter validation ok")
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
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"tiny MLX LoRA Flux backend adapter validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
