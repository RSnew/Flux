#!/usr/bin/env python3
"""Validate the Phase 10.6 llama.cpp C API runtime error matrix."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_c_api_error_matrix as runner


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_c_api_error_matrix.c"
CMAKE = ROOT / "flux" / "CMakeLists.txt"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"
MATRIX_JSON = ROOT / "benchmarks" / "c_api_runtime_error_matrix.json"


EXPECTED_CASES = {
    "missing_base_file": {
        "category": "pre_native_validation",
        "code": "artifact_not_found",
        "operation": "Model.attach_adapter",
    },
    "missing_lora_file": {
        "category": "pre_native_validation",
        "code": "artifact_not_found",
        "operation": "Model.attach_adapter",
    },
    "wrong_lora_sha256": {
        "category": "pre_native_validation",
        "code": "artifact_hash_mismatch",
        "operation": "Model.attach_adapter",
    },
    "wrong_base_sha256": {
        "category": "pre_native_validation",
        "code": "artifact_hash_mismatch",
        "operation": "Model.attach_adapter",
    },
    "incompatible_base_id": {
        "category": "pre_native_validation",
        "code": "incompatible_adapter",
        "operation": "Model.attach_adapter",
    },
    "failed_context_creation": {
        "category": "native_lifecycle",
        "code": "context_creation_failed",
        "operation": "Model.open",
        "returncode": 3,
        "failure_stage": "llama_init_from_model",
    },
    "failed_lora_attach": {
        "category": "native_lifecycle",
        "code": "lora_attach_failed",
        "operation": "Model.attach_adapter",
        "returncode": 5,
        "failure_stage": "llama_set_adapters_lora",
    },
    "double_detach_free_guardrails": {
        "category": "native_lifecycle",
        "code": "native_handle_already_released",
        "operation": "Model.detach_adapter",
        "returncode": 7,
        "failure_stage": "none",
    },
}


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing C API error matrix JSON: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("C API error matrix must be a JSON object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def require_number(value: dict[str, Any], field: str, *, positive: bool = False) -> None:
    item = value.get(field)
    if not isinstance(item, (int, float)) or isinstance(item, bool):
        raise AssertionError(f"{field} must be numeric: {item!r}")
    if positive and item <= 0:
        raise AssertionError(f"{field} must be positive: {item!r}")
    if not positive and item < 0:
        raise AssertionError(f"{field} must be non-negative: {item!r}")


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def validate_approved_model_path(path_text: str) -> Path:
    path = Path(path_text).resolve(strict=True)
    if str(path).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"fixture path is on system data volume: {path}")
    roots = [root.resolve() for root in adpt_v1.APPROVED_MODEL_FIXTURE_ROOTS if root.exists()]
    if not any(path_is_within(path, root) or path == root for root in roots):
        raise AssertionError(f"fixture path is outside approved model-fixtures roots: {path}")
    return path


def validate_source() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    required = (
        "#include <llama.h>",
        "#include <ggml.h>",
        "#include <ggml-backend.h>",
        "llama_model_load_from_file(model_path, model_params)",
        "llama_init_from_model(state->model, context_params)",
        "llama_adapter_lora_init(state->model, lora_path)",
        "llama_set_adapters_lora(state->ctx, adapters, 1, scales)",
        "llama_set_adapters_lora(state->ctx, NULL, 0, NULL)",
        "llama_adapter_lora_free(state->adapter)",
        "llama_free(state->ctx)",
        "llama_model_free(state->model)",
        "llama_backend_free()",
        "failed_context_creation",
        "failed_lora_attach",
        "double_detach_free_guardrails",
        "failure_injection=",
        "second_detach_guarded",
        "adapter_double_free_guarded",
        "tokens_generated=0",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"C API error matrix source missing required text: {missing}")
    forbidden = (
        "llama_decode",
        "llama_sampler_",
        "llama_tokenize",
        "llama_batch_get_one",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"10.6 error matrix must not generate tokens: {present}")


def validate_runner_source() -> None:
    text = (ROOT / "flux" / "tests" / "run_llamacpp_c_api_error_matrix.py").read_text(
        encoding="utf-8"
    )
    required = (
        "10.6 C API Runtime Error Matrix",
        "llamacpp_c_api_error_matrix.c",
        "APPROVED_MODEL_FIXTURE_ROOTS",
        "law_tinyllama_real_lora_v1.adpt",
        "missing_base_file",
        "missing_lora_file",
        "wrong_lora_sha256",
        "wrong_base_sha256",
        "incompatible_base_id",
        "failed_context_creation",
        "failed_lora_attach",
        "double_detach_free_guardrails",
        "runtime_error_response",
        "all_acquired_handles_released",
        "TemporaryDirectory",
        "LLAMACPP_C_API_ERROR_MATRIX_BUILD_DIR",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"C API error matrix runner missing required text: {missing}")


def validate_cmake_target() -> None:
    text = CMAKE.read_text(encoding="utf-8")
    required = (
        "add_executable(llamacpp_c_api_error_matrix EXCLUDE_FROM_ALL",
        "runtime/llamacpp_c_api_error_matrix.c",
        "target_link_libraries(llamacpp_c_api_error_matrix PRIVATE",
        "LLAMACPP_NATIVE_SHIM_INCLUDE_DIRS",
        "LLAMACPP_NATIVE_SHIM_LIBRARIES",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"CMake C API error matrix target missing required text: {missing}")


def validate_gate_entry() -> None:
    required = "validate_llamacpp_c_api_error_matrix.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 10.6 validator")
    if required not in REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 10.6 validator")


def validate_file_record(record: Any, *, label: str, expected_id_field: str, expected_id: str) -> Path:
    if not isinstance(record, dict):
        raise AssertionError(f"{label} must be an object")
    require_fields(record, ("path", "bytes", "sha256", expected_id_field), label)
    path = validate_approved_model_path(record["path"])
    if record["bytes"] != path.stat().st_size:
        raise AssertionError(f"{label} byte count mismatch")
    if record["sha256"] != adpt_v1.sha256_file(path):
        raise AssertionError(f"{label} sha256 mismatch")
    if record[expected_id_field] != expected_id:
        raise AssertionError(f"{label} {expected_id_field} mismatch")
    return path


def validate_artifacts(payload: dict[str, Any]) -> tuple[Path, Path]:
    base_path = validate_file_record(
        payload.get("base_model"),
        label="base_model",
        expected_id_field="model_id",
        expected_id=runner.BASE_MODEL_ID,
    )
    lora_path = validate_file_record(
        payload.get("lora_adapter"),
        label="lora_adapter",
        expected_id_field="adapter_id",
        expected_id=runner.LORA_ADAPTER_ID,
    )
    package = payload.get("adapter_package")
    if not isinstance(package, dict):
        raise AssertionError("adapter_package must be an object")
    require_fields(package, ("path", "bytes", "sha256", "adapter_id", "runtime_bridge"), "adapter_package")
    package_path = Path(package["path"]).resolve(strict=True)
    if package_path != runner.REAL_ADPT.resolve(strict=True):
        raise AssertionError(f"adapter_package path mismatch: {package_path}")
    if package["bytes"] != package_path.stat().st_size:
        raise AssertionError("adapter_package byte count mismatch")
    if package["sha256"] != adpt_v1.sha256_file(package_path):
        raise AssertionError("adapter_package sha256 mismatch")
    if package["adapter_id"] != runner.LORA_ADAPTER_ID:
        raise AssertionError("adapter_package adapter id mismatch")
    bridge = package["runtime_bridge"]
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    if Path(bridge["uri"]).resolve(strict=True) != lora_path:
        raise AssertionError("runtime_bridge LoRA path mismatch")
    if Path(bridge["base_model"]["uri"]).resolve(strict=True) != base_path:
        raise AssertionError("runtime_bridge base path mismatch")
    return base_path, lora_path


def validate_cleanup(case: dict[str, Any]) -> None:
    cleanup = case.get("cleanup")
    lifecycle = case.get("lifecycle")
    if not isinstance(cleanup, dict) or not isinstance(lifecycle, dict):
        raise AssertionError(f"{case.get('case_id')} cleanup/lifecycle must be objects")
    require_fields(
        cleanup,
        (
            "cleanup_order",
            "acquired_handles",
            "released_handles",
            "all_acquired_handles_released",
            "double_detach_guarded",
            "double_free_guarded",
        ),
        f"{case['case_id']}.cleanup",
    )
    if cleanup["all_acquired_handles_released"] is not True:
        raise AssertionError(f"{case['case_id']} did not release acquired handles: {cleanup}")
    if set(cleanup["acquired_handles"]) != set(cleanup["released_handles"]):
        raise AssertionError(f"{case['case_id']} acquired/released handles mismatch: {cleanup}")
    if lifecycle.get("active_lora_count_after_cleanup") != 0:
        raise AssertionError(f"{case['case_id']} active LoRA count after cleanup must be zero")
    if lifecycle.get("tokens_generated") != 0:
        raise AssertionError(f"{case['case_id']} must not generate tokens")


def validate_pre_native_case(case: dict[str, Any], spec: dict[str, Any]) -> None:
    if case.get("native_returncode") is not None:
        raise AssertionError(f"{case['case_id']} pre-native case must not run native process")
    if case.get("command") != []:
        raise AssertionError(f"{case['case_id']} pre-native case must not build a native command")
    cleanup = case["cleanup"]
    lifecycle = case["lifecycle"]
    if cleanup["acquired_handles"] or cleanup["released_handles"]:
        raise AssertionError(f"{case['case_id']} must acquire no native handles")
    if any(value for key, value in lifecycle.items() if isinstance(value, bool)):
        raise AssertionError(f"{case['case_id']} lifecycle bools must all be false before native entry")
    if spec["code"] == "artifact_not_found":
        details = case["error_response"]["error"]["details"]
        if "path" not in details:
            raise AssertionError(f"{case['case_id']} missing deterministic path detail")


def validate_native_case(case: dict[str, Any], spec: dict[str, Any], base_path: Path, lora_path: Path) -> None:
    command = case.get("command")
    if not isinstance(command, list) or len(command) != 6:
        raise AssertionError(f"{case['case_id']} native command shape mismatch: {command}")
    if command[1] != case["case_id"]:
        raise AssertionError(f"{case['case_id']} native command case id mismatch")
    if Path(command[2]).resolve(strict=True) != base_path:
        raise AssertionError(f"{case['case_id']} native command base path mismatch")
    if Path(command[3]).resolve(strict=True) != lora_path:
        raise AssertionError(f"{case['case_id']} native command LoRA path mismatch")
    if case.get("native_returncode") != spec["returncode"]:
        raise AssertionError(f"{case['case_id']} return code mismatch")

    lifecycle = case["lifecycle"]
    if lifecycle["backend_initialized"] is not True or lifecycle["backend_freed"] is not True:
        raise AssertionError(f"{case['case_id']} must initialize and free backend")
    if lifecycle["model_loaded"] is not True or lifecycle["model_freed"] is not True:
        raise AssertionError(f"{case['case_id']} must load and free model")
    if case["case_id"] == "failed_context_creation":
        if lifecycle["context_created"] is not False or lifecycle["lora_loaded"] is not False:
            raise AssertionError("failed_context_creation must fail before context/LoRA handles")
        if lifecycle["context_create_attempted"] is not True:
            raise AssertionError("failed_context_creation must record context create attempt")
    elif case["case_id"] == "failed_lora_attach":
        expected_true = (
            "context_created",
            "context_freed",
            "lora_loaded",
            "adapter_freed",
            "lora_attach_attempted",
        )
        for field in expected_true:
            if lifecycle[field] is not True:
                raise AssertionError(f"failed_lora_attach lifecycle.{field} must be true")
        if lifecycle["lora_attach_succeeded"] is not False:
            raise AssertionError("failed_lora_attach must not leave an attached LoRA")
        if lifecycle["attach_result"] == 0:
            raise AssertionError("failed_lora_attach attach_result must be non-zero")
    elif case["case_id"] == "double_detach_free_guardrails":
        expected_true = (
            "context_created",
            "context_freed",
            "lora_loaded",
            "adapter_freed",
            "lora_attach_attempted",
            "lora_attach_native_call_attempted",
            "lora_detach_attempted",
            "lora_detached",
            "second_detach_attempted",
            "second_detach_guarded",
            "adapter_double_free_guarded",
            "context_double_free_guarded",
            "model_double_free_guarded",
            "backend_double_free_guarded",
        )
        for field in expected_true:
            if lifecycle[field] is not True:
                raise AssertionError(f"double_detach_free_guardrails lifecycle.{field} must be true")
        if lifecycle["detach_result"] != 0 or lifecycle["second_detach_result"] == 0:
            raise AssertionError("double detach guardrail results are not deterministic")
        if case["cleanup"]["double_detach_guarded"] is not True:
            raise AssertionError("double detach guardrail must be recorded")
        if case["cleanup"]["double_free_guarded"] is not True:
            raise AssertionError("double free guardrails must be recorded")

    details = case["error_response"]["error"]["details"]
    if details.get("failure_stage") != spec["failure_stage"]:
        raise AssertionError(f"{case['case_id']} failure stage mismatch: {details}")
    if details.get("all_acquired_handles_released") is not True:
        raise AssertionError(f"{case['case_id']} error details must report released handles")

    timing = case.get("timing_ms")
    metrics = case.get("metrics")
    if not isinstance(timing, dict) or not isinstance(metrics, dict):
        raise AssertionError(f"{case['case_id']} native timing/metrics must be objects")
    require_number(timing, "total_ms", positive=True)
    require_number(metrics, "mapped_mib", positive=True)
    require_number(metrics, "rss_mib")
    if metrics["mapped_bytes"] != base_path.stat().st_size + lora_path.stat().st_size:
        raise AssertionError(f"{case['case_id']} mapped bytes mismatch")


def validate_case(case: Any, base_path: Path, lora_path: Path) -> None:
    if not isinstance(case, dict):
        raise AssertionError("case must be an object")
    require_fields(
        case,
        (
            "case_id",
            "category",
            "ok",
            "expected_error_code",
            "error_response",
            "native_returncode",
            "command",
            "lifecycle",
            "cleanup",
            "notes",
        ),
        "case",
    )
    case_id = case["case_id"]
    if case_id not in EXPECTED_CASES:
        raise AssertionError(f"unexpected case id: {case_id}")
    spec = EXPECTED_CASES[case_id]
    if case["category"] != spec["category"]:
        raise AssertionError(f"{case_id} category mismatch")
    if case["ok"] is not False:
        raise AssertionError(f"{case_id} must be an error case")
    if case["expected_error_code"] != spec["code"]:
        raise AssertionError(f"{case_id} expected error code mismatch")

    response = case["error_response"]
    adpt_v1.validate_runtime_error_response(response)
    if response["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError(f"{case_id} backend mismatch in error response")
    if response["operation"] != spec["operation"]:
        raise AssertionError(f"{case_id} operation mismatch in error response")
    if response["error"]["code"] != spec["code"]:
        raise AssertionError(f"{case_id} error code mismatch: {response}")
    if response["error"]["retryable"] is not False:
        raise AssertionError(f"{case_id} error must not be retryable by default")
    if "command" in response["error"]["details"]:
        raise AssertionError(f"{case_id} must not expose a launch command in error details")

    validate_cleanup(case)
    if spec["category"] == "pre_native_validation":
        validate_pre_native_case(case, spec)
    else:
        validate_native_case(case, spec, base_path, lora_path)


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "created_at",
            "ok",
            "backend",
            "fixture_root",
            "base_model",
            "lora_adapter",
            "adapter_package",
            "build_metadata",
            "summary",
            "cases",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "10.6 C API Runtime Error Matrix":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("matrix payload must be ok after expected errors are captured")
    if payload["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("matrix backend mismatch")

    base_path, lora_path = validate_artifacts(payload)
    summary = payload["summary"]
    if not isinstance(summary, dict):
        raise AssertionError("summary must be an object")
    if summary.get("case_ids") != list(EXPECTED_CASES):
        raise AssertionError(f"summary case order mismatch: {summary.get('case_ids')}")
    if summary.get("case_count") != len(EXPECTED_CASES):
        raise AssertionError("summary case count mismatch")
    if summary.get("all_errors_structured") is not True:
        raise AssertionError("summary must report structured errors")
    if summary.get("all_acquired_handles_released") is not True:
        raise AssertionError("summary must report released native handles")
    if summary.get("tokens_generated") != 0:
        raise AssertionError("10.6 must not generate tokens")

    cases = payload["cases"]
    if not isinstance(cases, list) or len(cases) != len(EXPECTED_CASES):
        raise AssertionError("cases must contain the expected matrix rows")
    case_ids = [case.get("case_id") for case in cases if isinstance(case, dict)]
    if case_ids != list(EXPECTED_CASES):
        raise AssertionError(f"case order mismatch: {case_ids}")
    for case in cases:
        validate_case(case, base_path, lora_path)


def validate_ephemeral_run() -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-c-api-error-matrix-validate-") as temp_dir:
        output = Path(temp_dir) / "c_api_runtime_error_matrix.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_llamacpp_c_api_error_matrix.py",
                "--output",
                str(output),
                "--ctx-size",
                "128",
                "--threads",
                "4",
            ],
            cwd=ROOT,
            env=env,
            timeout=180,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("10.6 validator changed repo status during ephemeral matrix run")


def main() -> int:
    validate_source()
    validate_runner_source()
    validate_cmake_target()
    validate_gate_entry()
    validate_payload(load_json(MATRIX_JSON))
    validate_ephemeral_run()
    print("llama.cpp C API runtime error matrix validation ok")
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
        print(f"llama.cpp C API runtime error matrix validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
