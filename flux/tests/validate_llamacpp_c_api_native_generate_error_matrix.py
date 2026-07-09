#!/usr/bin/env python3
"""Validate the Phase 11.3 native C API generation error matrix."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_c_api_native_generate_error_matrix as runner
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_c_api_generate_smoke.c"
ADPT_V1 = ROOT / "flux" / "tests" / "adpt_v1.py"
RUNNER = ROOT / "flux" / "tests" / "run_llamacpp_c_api_native_generate_error_matrix.py"
MATRIX_JSON = ROOT / "benchmarks" / "c_api_native_generate_error_matrix.json"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

EXPECTED_CASE_SPECS = {
    spec["case_id"]: spec for spec in (*runner.WRAPPER_CASES, *runner.NATIVE_CASES)
}
EXPECTED_CASE_IDS = list(EXPECTED_CASE_SPECS)
EXPECTED_SUCCESS_CLEANUP_ORDER = [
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
        raise AssertionError(f"missing 11.3 native generate error matrix JSON: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("11.3 matrix JSON must be an object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def scan_payload_for_cli_markers(value: Any, path: str = "$") -> None:
    forbidden = ("llama-cli", "llama_cpp_cli", "LLAMACPP_CLI_BACKEND", "fallback_generate")
    if isinstance(value, str):
        present = [item for item in forbidden if item in value]
        if present:
            raise AssertionError(f"payload field {path} contains forbidden CLI fallback marker: {present}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            scan_payload_for_cli_markers(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            scan_payload_for_cli_markers(item, f"{path}.{key}")


def validate_sources() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    required_source = (
        "failure_case",
        "tokenization_failure",
        "context_window_overflow",
        "decode_failure",
        "sampler_selection_failure",
        "partial_generation_cleanup",
        "llama_tokenize(",
        "llama_decode(ctx, prompt_batch)",
        "llama_sampler_sample(sampler, ctx, -1)",
        "llama_decode(ctx, generation_batch)",
        "all_acquired_handles_released",
        "cleanup_order=%s",
        "token_budget_bounded",
        "requested_max_tokens > 8",
    )
    missing_source = [item for item in required_source if item not in source]
    if missing_source:
        raise AssertionError(f"C generate harness missing 11.3 markers: {missing_source}")
    if "llama-cli" in source or "system(" in source or "popen(" in source:
        raise AssertionError("C generate harness must not invoke a CLI fallback")

    adpt_text = ADPT_V1.read_text(encoding="utf-8")
    required_adpt = (
        "FLUX_LLAMA_CPP_C_API_GENERATE_FAILURE_CASE",
        "llamacpp_c_api_generate_smoke failed",
        "_native_generate_failure_details",
        "all_acquired_handles_released",
        "token_budget_bounded",
        "native_command",
    )
    missing_adpt = [item for item in required_adpt if item not in adpt_text]
    if missing_adpt:
        raise AssertionError(f"adpt_v1 native generate error parser missing markers: {missing_adpt}")
    if "parsed_error" not in adpt_text:
        raise AssertionError("adpt_v1 must parse native failed output before raising RuntimeAPIError")

    runner_text = RUNNER.read_text(encoding="utf-8")
    required_runner = (
        "11.3 Native Generation Error Matrix",
        "backend=llama.cpp-c-api Model.generate",
        "invalid_token_budget_zero",
        "invalid_token_budget_exceeds_cap",
        "tokenization_failure",
        "context_window_overflow",
        "decode_failure_injection",
        "sampler_selection_failure",
        "partial_generation_cleanup",
        "LLAMACPP_C_API_GENERATE_FAILURE_ENV",
    )
    missing_runner = [item for item in required_runner if item not in runner_text]
    if missing_runner:
        raise AssertionError(f"11.3 runner missing markers: {missing_runner}")


def validate_gate_entry() -> None:
    required = "validate_llamacpp_c_api_native_generate_error_matrix.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 11.3 validator")
    if required not in REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 11.3 validator")


def validate_approved_path(path_text: str) -> Path:
    path = Path(path_text).resolve(strict=True)
    lora_runner.validate_approved_model_path(path)
    return path


def validate_artifacts(payload: dict[str, Any]) -> tuple[Path, Path]:
    base = payload.get("base_model")
    lora = payload.get("lora_adapter")
    package = payload.get("adapter_package")
    if not isinstance(base, dict) or not isinstance(lora, dict) or not isinstance(package, dict):
        raise AssertionError("base_model, lora_adapter, and adapter_package must be objects")
    require_fields(base, ("path", "bytes", "sha256", "model_id"), "base_model")
    require_fields(lora, ("path", "bytes", "sha256", "adapter_id"), "lora_adapter")
    require_fields(package, ("path", "bytes", "sha256", "adapter_id", "runtime_bridge"), "adapter_package")

    base_path = validate_approved_path(base["path"])
    lora_path = validate_approved_path(lora["path"])
    if base_path.stat().st_size != base["bytes"] or base["sha256"] != adpt_v1.sha256_file(base_path):
        raise AssertionError("base model bytes/sha256 mismatch")
    if lora_path.stat().st_size != lora["bytes"] or lora["sha256"] != adpt_v1.sha256_file(lora_path):
        raise AssertionError("LoRA bytes/sha256 mismatch")
    if base["model_id"] != runner.BASE_MODEL_ID:
        raise AssertionError("base model id mismatch")
    if lora["adapter_id"] != runner.LORA_ADAPTER_ID:
        raise AssertionError("LoRA adapter id mismatch")

    package_path = Path(package["path"]).resolve(strict=True)
    if package_path != runner.REAL_ADPT.resolve(strict=True):
        raise AssertionError("ADPT package path mismatch")
    if package["bytes"] != package_path.stat().st_size:
        raise AssertionError("ADPT package byte count mismatch")
    if package["sha256"] != adpt_v1.sha256_file(package_path):
        raise AssertionError("ADPT package sha256 mismatch")
    adpt_v1.validate_adapter_runtime_bridge(package["runtime_bridge"])
    if Path(package["runtime_bridge"]["uri"]).resolve(strict=True) != lora_path:
        raise AssertionError("runtime_bridge LoRA path mismatch")
    if Path(package["runtime_bridge"]["base_model"]["uri"]).resolve(strict=True) != base_path:
        raise AssertionError("runtime_bridge base path mismatch")
    return base_path, lora_path


def validate_cleanup(case: dict[str, Any], spec: dict[str, Any]) -> None:
    cleanup = case.get("cleanup")
    lifecycle = case.get("lifecycle")
    if not isinstance(cleanup, dict) or not isinstance(lifecycle, dict):
        raise AssertionError(f"{case['case_id']} cleanup/lifecycle must be objects")
    require_fields(
        cleanup,
        ("cleanup_order", "acquired_handles", "released_handles", "all_acquired_handles_released", "active_lora_count_after_detach"),
        f"{case['case_id']}.cleanup",
    )
    if cleanup["all_acquired_handles_released"] is not True:
        raise AssertionError(f"{case['case_id']} did not release acquired handles")
    if set(cleanup["acquired_handles"]) != set(cleanup["released_handles"]):
        raise AssertionError(f"{case['case_id']} acquired/released handle mismatch")
    if cleanup["active_lora_count_after_detach"] != 0:
        raise AssertionError(f"{case['case_id']} must leave zero active LoRA adapters")

    if spec["category"] == "flux_request_validation":
        if cleanup["cleanup_order"] or cleanup["acquired_handles"] or cleanup["released_handles"]:
            raise AssertionError(f"{case['case_id']} must not acquire native handles")
        return

    order = cleanup["cleanup_order"]
    if not isinstance(order, list) or not order:
        raise AssertionError(f"{case['case_id']} must record native cleanup order")
    positions = [EXPECTED_SUCCESS_CLEANUP_ORDER.index(item) for item in order]
    if positions != sorted(positions):
        raise AssertionError(f"{case['case_id']} cleanup order is not deterministic: {order}")

    for handle in ("backend", "model", "context", "adapter"):
        if handle not in cleanup["acquired_handles"] or handle not in cleanup["released_handles"]:
            raise AssertionError(f"{case['case_id']} must acquire and release {handle}")
    if case["case_id"] in {"decode_failure_injection", "sampler_selection_failure", "partial_generation_cleanup"}:
        for handle in ("sampler", "prompt_batch", "generation_batch"):
            if handle not in cleanup["acquired_handles"] or handle not in cleanup["released_handles"]:
                raise AssertionError(f"{case['case_id']} must release {handle}")
    else:
        for handle in ("sampler", "prompt_batch", "generation_batch"):
            if handle in cleanup["acquired_handles"]:
                raise AssertionError(f"{case['case_id']} must fail before acquiring {handle}")


def validate_case(case: Any) -> None:
    if not isinstance(case, dict):
        raise AssertionError("case must be an object")
    require_fields(
        case,
        (
            "case_id",
            "category",
            "ok",
            "expected_error_code",
            "expected_failure_stage",
            "error_response",
            "native_returncode",
            "failure_case",
            "failure_injection",
            "failure_stage",
            "max_tokens",
            "token_budget_bounded",
            "tokens_generated",
            "cleanup",
            "lifecycle",
            "attach",
            "detach",
        ),
        "case",
    )
    case_id = case["case_id"]
    if case_id not in EXPECTED_CASE_SPECS:
        raise AssertionError(f"unexpected 11.3 case id: {case_id}")
    spec = EXPECTED_CASE_SPECS[case_id]
    if case["category"] != spec["category"]:
        raise AssertionError(f"{case_id} category mismatch")
    if case["ok"] is not False:
        raise AssertionError(f"{case_id} must be an expected error case")
    if case["expected_error_code"] != spec["expected_error_code"]:
        raise AssertionError(f"{case_id} expected error code mismatch")
    if case["expected_failure_stage"] != spec["expected_failure_stage"]:
        raise AssertionError(f"{case_id} expected failure stage mismatch")
    if case["failure_stage"] != spec["expected_failure_stage"]:
        raise AssertionError(f"{case_id} actual failure stage mismatch: {case['failure_stage']}")
    if case["failure_case"] != spec["failure_case"]:
        raise AssertionError(f"{case_id} failure_case mismatch")
    if case["native_returncode"] != spec["native_returncode"]:
        raise AssertionError(f"{case_id} native returncode mismatch: {case['native_returncode']}")
    if case["token_budget_bounded"] is not True:
        raise AssertionError(f"{case_id} must report a bounded token budget")

    response = case["error_response"]
    adpt_v1.validate_runtime_error_response(response)
    if response["operation"] != "Model.generate":
        raise AssertionError(f"{case_id} error operation mismatch")
    if response["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError(f"{case_id} error backend mismatch")
    if response["error"]["code"] != spec["expected_error_code"]:
        raise AssertionError(f"{case_id} error code mismatch")
    if "command" in response["error"]["details"] or "native_command" in response["error"]["details"]:
        raise AssertionError(f"{case_id} error details must not expose temp native command paths")

    adpt_v1.validate_runtime_success_response(case["attach"])
    adpt_v1.validate_runtime_success_response(case["detach"])
    if case["detach"]["attached_adapters"]:
        raise AssertionError(f"{case_id} detach must leave empty attached adapters")

    tokens = case["tokens_generated"]
    if not isinstance(tokens, int):
        raise AssertionError(f"{case_id} tokens_generated must be an integer")
    if spec["category"] == "native_generate":
        if case["max_tokens"] <= 0 or case["max_tokens"] > 8:
            raise AssertionError(f"{case_id} native token budget must be 1..8")
        if tokens < spec["expected_min_tokens_generated"] or tokens > spec["expected_max_tokens_generated"]:
            raise AssertionError(f"{case_id} generated token count mismatch: {tokens}")
        if case_id == "context_window_overflow":
            lifecycle = case["lifecycle"]
            if lifecycle["prompt_token_count"] + case["max_tokens"] + 1 <= lifecycle["actual_n_ctx"]:
                raise AssertionError("context_window_overflow must prove prompt plus budget exceeds n_ctx")
        if case_id == "partial_generation_cleanup":
            lifecycle = case["lifecycle"]
            if lifecycle["last_decode_result"] == 0:
                raise AssertionError("partial_generation_cleanup must fail generated-token decode")
            if lifecycle["generated_decode_count"] != 0:
                raise AssertionError("partial_generation_cleanup should fail before accepting generated decode")
    else:
        if case["native_returncode"] is not None or tokens != 0:
            raise AssertionError(f"{case_id} wrapper validation must not enter native generation")

    validate_cleanup(case, spec)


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
            "failure_env",
            "base_model",
            "lora_adapter",
            "adapter_package",
            "limits",
            "build_metadata",
            "summary",
            "cases",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "11.3 Native Generation Error Matrix":
        raise AssertionError(f"unexpected task id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("11.3 payload must be ok after expected errors are captured")
    if payload["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("backend mismatch")
    if payload["operation"] != "Model.generate":
        raise AssertionError("operation mismatch")
    if payload["native_generate_enabled"] is not True or payload["fallback_backend"] is not None:
        raise AssertionError("native generation must be enabled with no fallback backend")
    if payload["failure_env"] != adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV:
        raise AssertionError("failure env mismatch")

    scan_payload_for_cli_markers(payload)
    validate_artifacts(payload)

    limits = payload["limits"]
    if limits.get("native_max_tokens_per_case") != runner.NATIVE_TOKEN_BUDGET:
        raise AssertionError("native token budget limit mismatch")
    if limits.get("native_max_supported_tokens") != 8:
        raise AssertionError("native max supported token limit mismatch")
    if limits.get("unbounded_token_stream") is not False:
        raise AssertionError("11.3 matrix must not allow an unbounded token stream")

    summary = payload["summary"]
    if summary.get("case_ids") != EXPECTED_CASE_IDS:
        raise AssertionError(f"case order mismatch: {summary.get('case_ids')}")
    if summary.get("case_count") != len(EXPECTED_CASE_IDS):
        raise AssertionError("case count mismatch")
    if summary.get("all_errors_structured") is not True:
        raise AssertionError("summary must report structured errors")
    if summary.get("all_acquired_handles_released") is not True:
        raise AssertionError("summary must report released native handles")
    if summary.get("no_llama_cli_fallback") is not True:
        raise AssertionError("summary must report no CLI fallback")
    if summary.get("max_tokens_generated") != 1:
        raise AssertionError("only partial_generation_cleanup should generate one partial token")

    cases = payload["cases"]
    if not isinstance(cases, list) or len(cases) != len(EXPECTED_CASE_IDS):
        raise AssertionError("cases must contain the expected 11.3 rows")
    case_ids = [case.get("case_id") for case in cases if isinstance(case, dict)]
    if case_ids != EXPECTED_CASE_IDS:
        raise AssertionError(f"case order mismatch: {case_ids}")
    for case in cases:
        validate_case(case)


def validate_ephemeral_run() -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-c-api-native-generate-errors-") as temp_dir:
        output = Path(temp_dir) / "c_api_native_generate_error_matrix.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_llamacpp_c_api_native_generate_error_matrix.py",
                "--output",
                str(output),
                "--threads",
                "4",
                "--timeout",
                "120",
            ],
            cwd=ROOT,
            env=env,
            timeout=360,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("11.3 validator changed repo status during ephemeral matrix run")


def main() -> int:
    validate_sources()
    validate_gate_entry()
    validate_payload(load_json(MATRIX_JSON))
    validate_ephemeral_run()
    print("llama.cpp C API native generate error matrix validation ok")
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
        print(f"llama.cpp C API native generate error matrix validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
