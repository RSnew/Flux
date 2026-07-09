#!/usr/bin/env python3
"""Validate the Phase 11.4 native C API generate benchmark guardrail."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import run_llamacpp_c_api_native_generate_benchmark_guardrail as runner
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "flux" / "tests" / "run_llamacpp_c_api_native_generate_benchmark_guardrail.py"
VALIDATOR = ROOT / "flux" / "tests" / "validate_llamacpp_c_api_native_generate_benchmark_guardrail.py"
BENCHMARK = ROOT / "benchmarks" / "c_api_native_generate_benchmark_guardrail.json"
SCHEMA = ROOT / "docs" / "native-generate-benchmark-guardrail.schema.json"
POLICY = ROOT / "docs" / "native-generate-benchmark-guardrail.md"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
REGRESSION_GATE_VALIDATOR = ROOT / "flux" / "tests" / "validate_regression_gate.py"

EXPECTED_PHASE_IDS = [
    "phase9_cli_model_api",
    "phase10_c_api_attach_detach",
    "phase11_c_api_native_generate_baseline",
    "phase11_c_api_native_generate_current",
]


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing JSON artifact: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError(f"JSON artifact must be an object: {path}")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def require_numeric(value: dict[str, Any], field: str, *, positive: bool = False) -> None:
    item = value.get(field)
    if not isinstance(item, (int, float)) or isinstance(item, bool):
        raise AssertionError(f"{field} must be numeric: {item!r}")
    if positive and item <= 0:
        raise AssertionError(f"{field} must be positive: {item!r}")
    if not positive and item < 0:
        raise AssertionError(f"{field} must be non-negative: {item!r}")


def assert_close(actual: float, expected: float, label: str, tolerance: float = 0.000001) -> None:
    if abs(float(actual) - float(expected)) > tolerance:
        raise AssertionError(f"{label} mismatch: {actual} != {expected}")


def validate_source_markers() -> None:
    text = RUNNER.read_text(encoding="utf-8")
    required = (
        "11.4 Native Generate Benchmark Guardrail",
        "run_current_native_generate",
        "backend=adpt_v1.LLAMACPP_C_API_BACKEND",
        "model.generate(",
        "llama_cpp_c_api",
        "row_from_phase9",
        "row_from_phase10",
        "row_from_phase11_baseline",
        "baseline_recording_conservative",
        "current run does not invoke llama-cli",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"11.4 runner missing required markers: {missing}")
    forbidden = (
        "run_llamacpp_c_api_backend_comparison",
        "shutil.which(\"llama-cli\")",
        "subprocess.run([\"llama-cli\"",
        "subprocess.check_call([\"llama-cli\"",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"11.4 runner must not launch llama-cli: {present}")


def validate_schema_and_policy() -> None:
    schema = load_json(SCHEMA)
    if schema.get("title") != "Native C API generate benchmark guardrail v1":
        raise AssertionError("schema title mismatch")
    required = schema.get("required")
    if not isinstance(required, list):
        raise AssertionError("schema must include a required array")
    for field in (
        "benchmark_rows",
        "comparisons",
        "guardrails",
        "current_run",
        "threshold_policy",
    ):
        if field not in required:
            raise AssertionError(f"schema missing required top-level field: {field}")
    row_schema = schema.get("$defs", {}).get("benchmark_row", {})
    row_required = row_schema.get("required")
    if row_required != list(runner.ROW_FIELDS):
        raise AssertionError("schema benchmark row fields drifted from runner.ROW_FIELDS")

    policy = POLICY.read_text(encoding="utf-8")
    required_policy = (
        "Hard Failures",
        "Soft Guardrails",
        "baseline",
        "llama.cpp-c-api",
        "prompt_decode_ms",
        "tokens_per_second",
        "1..8",
    )
    missing_policy = [item for item in required_policy if item not in policy]
    if missing_policy:
        raise AssertionError(f"threshold policy doc missing text: {missing_policy}")


def validate_gate_entry() -> None:
    required = "validate_llamacpp_c_api_native_generate_benchmark_guardrail.py"
    if required not in GATE.read_text(encoding="utf-8"):
        raise AssertionError("regression gate script missing 11.4 validator")
    if required not in REGRESSION_GATE_VALIDATOR.read_text(encoding="utf-8"):
        raise AssertionError("regression gate validator missing 11.4 validator")


def validate_approved_file(record: Any, *, label: str, expected_bytes: int, expected_sha256: str) -> Path:
    if not isinstance(record, dict):
        raise AssertionError(f"{label} must be an object")
    require_fields(record, ("path", "bytes", "sha256"), label)
    path = Path(record["path"]).resolve()
    lora_runner.validate_approved_model_path(path)
    if record["bytes"] != expected_bytes or path.stat().st_size != expected_bytes:
        raise AssertionError(f"{label} byte count mismatch")
    digest = adpt_v1.sha256_file(path)
    if record["sha256"] != digest or digest != expected_sha256:
        raise AssertionError(f"{label} sha256 mismatch")
    return path


def validate_artifacts(payload: dict[str, Any]) -> None:
    base_path = validate_approved_file(
        payload.get("base_model"),
        label="base_model",
        expected_bytes=lora_runner.BASE_EXPECTED_BYTES,
        expected_sha256=lora_runner.BASE_EXPECTED_SHA256,
    )
    if payload["base_model"].get("model_id") != lora_runner.BASE_MODEL_ID:
        raise AssertionError("base model id mismatch")
    lora_path = validate_approved_file(
        payload.get("lora_adapter"),
        label="lora_adapter",
        expected_bytes=lora_runner.LORA_EXPECTED_BYTES,
        expected_sha256=lora_runner.LORA_EXPECTED_SHA256,
    )
    if payload["lora_adapter"].get("adapter_id") != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("LoRA adapter id mismatch")

    package = payload.get("adapter_package")
    if not isinstance(package, dict):
        raise AssertionError("adapter_package must be an object")
    require_fields(package, ("path", "bytes", "sha256", "adapter_id", "runtime_bridge"), "adapter_package")
    package_path = Path(package["path"]).resolve()
    if package_path != runner.REAL_ADPT.resolve():
        raise AssertionError(f"adapter_package path mismatch: {package_path}")
    if package["adapter_id"] != lora_runner.LORA_ADAPTER_ID:
        raise AssertionError("adapter_package adapter id mismatch")
    if package["bytes"] != package_path.stat().st_size:
        raise AssertionError("adapter_package byte count mismatch")
    if package["sha256"] != adpt_v1.sha256_file(package_path):
        raise AssertionError("adapter_package sha256 mismatch")
    bridge = package["runtime_bridge"]
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    if Path(bridge["uri"]).resolve() != lora_path:
        raise AssertionError("runtime_bridge LoRA path mismatch")
    if Path(bridge["base_model"]["uri"]).resolve() != base_path:
        raise AssertionError("runtime_bridge base path mismatch")


def validate_row_shape(row: Any) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise AssertionError("benchmark row must be an object")
    if set(row) != set(runner.ROW_FIELDS):
        missing = sorted(set(runner.ROW_FIELDS) - set(row))
        extra = sorted(set(row) - set(runner.ROW_FIELDS))
        raise AssertionError(f"benchmark row field drift missing={missing} extra={extra}")
    for field in ("phase_id", "source_task_id", "source_path", "backend", "operation", "notes"):
        if not isinstance(row[field], str) or not row[field]:
            raise AssertionError(f"row.{field} must be a non-empty string")
    for field in ("load_ms", "attach_ms", "detach_ms", "rss_mib", "mapped_mib"):
        require_numeric(row, field, positive=field in {"rss_mib", "mapped_mib"})
    for field in ("prompt_decode_ms", "first_token_ms", "generate_ms", "total_generation_ms", "tokens_per_second"):
        if row[field] is not None:
            require_numeric(row, field, positive=True)
    for field in ("generated_tokens", "active_lora_count_after_detach"):
        if not isinstance(row[field], int) or isinstance(row[field], bool) or row[field] < 0:
            raise AssertionError(f"row.{field} must be a non-negative integer")
    if row["max_tokens"] is not None and (
        not isinstance(row["max_tokens"], int)
        or isinstance(row["max_tokens"], bool)
        or row["max_tokens"] <= 0
    ):
        raise AssertionError("row.max_tokens must be null or a positive integer")
    for field in ("no_cli_fallback", "native_generate_enabled", "bounded_token_budget", "use_mmap", "use_mlock"):
        if not isinstance(row[field], bool):
            raise AssertionError(f"row.{field} must be boolean")
    if row["n_gpu_layers"] is not None and (
        not isinstance(row["n_gpu_layers"], int)
        or isinstance(row["n_gpu_layers"], bool)
        or row["n_gpu_layers"] < 0
    ):
        raise AssertionError("row.n_gpu_layers must be null or a non-negative integer")
    if not 100.0 <= row["mapped_mib"] <= 2000.0:
        raise AssertionError(f"row mapped_mib has implausible units: {row}")
    if not 100.0 <= row["rss_mib"] <= 5000.0:
        raise AssertionError(f"row rss_mib has implausible units: {row}")
    return row


def validate_rows(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = payload.get("benchmark_rows")
    if not isinstance(rows, list):
        raise AssertionError("benchmark_rows must be an array")
    if [row.get("phase_id") for row in rows if isinstance(row, dict)] != EXPECTED_PHASE_IDS:
        raise AssertionError("benchmark row order must compare Phase 9, Phase 10, Phase 11 baseline, and current")
    shaped = [validate_row_shape(row) for row in rows]
    by_phase = {row["phase_id"]: row for row in shaped}

    phase9 = by_phase["phase9_cli_model_api"]
    if phase9["backend"] != adpt_v1.LLAMACPP_CLI_BACKEND:
        raise AssertionError("Phase 9 row must be the CLI backend baseline")
    if phase9["no_cli_fallback"] is not False or phase9["native_generate_enabled"] is not False:
        raise AssertionError("Phase 9 row must explicitly be a CLI baseline, not native generate")
    if phase9["active_lora_count_after_detach"] != 0:
        raise AssertionError("Phase 9 detach baseline must be empty")

    phase10 = by_phase["phase10_c_api_attach_detach"]
    if phase10["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("Phase 10 row must be C API attach/detach")
    if phase10["generated_tokens"] != 0:
        raise AssertionError("Phase 10 attach/detach row must not generate tokens")
    if phase10["prompt_decode_ms"] is not None or phase10["tokens_per_second"] is not None:
        raise AssertionError("Phase 10 attach/detach row must mark generation-only metrics null")
    if phase10["active_lora_count_after_detach"] != 0:
        raise AssertionError("Phase 10 detach must clear active adapters")

    for phase_id in ("phase11_c_api_native_generate_baseline", "phase11_c_api_native_generate_current"):
        row = by_phase[phase_id]
        if row["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
            raise AssertionError(f"{phase_id} backend mismatch")
        if row["native_generate_enabled"] is not True:
            raise AssertionError(f"{phase_id} must enable native generation")
        if row["no_cli_fallback"] is not True:
            raise AssertionError(f"{phase_id} must not contain CLI fallback detail")
        if row["bounded_token_budget"] is not True:
            raise AssertionError(f"{phase_id} must report bounded token budget")
        if row["max_tokens"] is None or row["max_tokens"] > runner.NATIVE_MAX_SUPPORTED_TOKENS:
            raise AssertionError(f"{phase_id} max token budget is not bounded")
        if row["generated_tokens"] <= 0 or row["generated_tokens"] > row["max_tokens"]:
            raise AssertionError(f"{phase_id} generated token count is invalid")
        if row["active_lora_count_after_detach"] != 0:
            raise AssertionError(f"{phase_id} detach must leave empty state")
        if row["use_mmap"] is not True or row["use_mlock"] is not False or row["n_gpu_layers"] != 0:
            raise AssertionError(f"{phase_id} mmap/mlock/gpu flags drifted")
    return by_phase


def validate_current_run(payload: dict[str, Any], current_row: dict[str, Any]) -> None:
    current = payload.get("current_run")
    if not isinstance(current, dict):
        raise AssertionError("current_run must be an object")
    require_fields(current, ("open", "attach", "generate", "detach", "benchmark", "metrics", "llama_cpp_c_api"), "current_run")
    adpt_v1.validate_runtime_success_response(current["attach"])
    adpt_v1.validate_runtime_generate_response(current["generate"])
    adpt_v1.validate_runtime_success_response(current["detach"])
    if current["open"]["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("current open backend mismatch")
    if current["detach"]["attached_adapters"]:
        raise AssertionError("current detach must leave no attached adapters")
    if "llama_cpp_cli" in current["generate"]:
        raise AssertionError("current C API generate response must not include llama_cpp_cli")
    detail = current["llama_cpp_c_api"]
    if current["generate"]["llama_cpp_c_api"] != detail:
        raise AssertionError("current top-level C API detail must match Model.generate detail")
    if detail["native_generate_enabled"] is not True:
        raise AssertionError("current native generate flag must be true")
    if detail["fallback_backend"] is not None or detail["fallback_reason"] is not None:
        raise AssertionError("current C API detail must not have fallback backend")
    native_command = detail["native_command"]
    if not isinstance(native_command, list) or any("llama-cli" in item for item in native_command):
        raise AssertionError(f"current native command must not call llama-cli: {native_command}")
    if detail["generated_tokens"] > payload["max_tokens"] or payload["max_tokens"] > runner.NATIVE_MAX_SUPPORTED_TOKENS:
        raise AssertionError("current token budget is not bounded")
    if detail["model_use_mmap"] is not True or detail["model_use_mlock"] is not False:
        raise AssertionError("current C API mmap/mlock flags drifted")
    if detail["model_n_gpu_layers"] != 0:
        raise AssertionError("current C API generation must keep n_gpu_layers=0")
    metrics = current["metrics"]
    for field in (
        "load_ms",
        "attach_ms",
        "prompt_decode_ms",
        "first_token_ms",
        "generate_ms",
        "total_generation_ms",
        "rss_mib",
        "mapped_mib",
        "tokens_per_second",
    ):
        require_numeric(metrics, field, positive=True)
        assert_close(metrics[field], current_row[field], f"current row {field}")
    require_numeric(metrics, "detach_ms")
    assert_close(metrics["detach_ms"], current_row["detach_ms"], "current row detach_ms")
    adpt_v1.validate_benchmark_v1_record(current["benchmark"])
    benchmark = current["benchmark"]
    for field in ("load_ms", "attach_ms", "first_token_ms", "generate_ms", "detach_ms", "rss_mib", "mapped_mib"):
        assert_close(benchmark[field], current_row[field], f"current benchmark {field}")
    if benchmark["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("current benchmark backend mismatch")
    if benchmark["prompt_hash"] != payload["prompt_hash"]:
        raise AssertionError("current benchmark prompt hash mismatch")


def validate_comparisons_and_guardrails(payload: dict[str, Any]) -> None:
    rows = payload["benchmark_rows"]
    expected_comparisons = runner.comparison_from_rows(rows)
    if payload["comparisons"] != expected_comparisons:
        raise AssertionError("comparison ratios/deltas do not match benchmark rows")
    expected_guardrails = runner.evaluate_guardrails(rows, payload["current_run"])
    if payload["guardrails"] != expected_guardrails:
        raise AssertionError("guardrail evaluation does not match benchmark rows")
    guardrails = payload["guardrails"]
    if guardrails["hard_failures"]:
        raise AssertionError(f"11.4 hard guardrails failed: {guardrails['hard_failures']}")
    if guardrails["mode"] != "baseline_recording_conservative":
        raise AssertionError("guardrail mode mismatch")
    if guardrails["hard_fail_policy"] != list(runner.HARD_FAIL_POLICY):
        raise AssertionError("hard fail policy mismatch")
    if guardrails["soft_thresholds"] != runner.SOFT_GUARDRAIL_THRESHOLDS:
        raise AssertionError("soft thresholds mismatch")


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
            "prompt",
            "prompt_hash",
            "max_tokens",
            "limits",
            "base_model",
            "lora_adapter",
            "adapter_package",
            "schema",
            "threshold_policy",
            "baseline_sources",
            "benchmark_rows",
            "comparisons",
            "guardrails",
            "current_run",
            "timing_notes",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "11.4 Native Generate Benchmark Guardrail":
        raise AssertionError(f"unexpected task id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("11.4 payload must be ok after hard guardrails pass")
    if payload["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError("11.4 backend mismatch")
    if payload["operation"] != "Model.generate":
        raise AssertionError("11.4 operation mismatch")
    if payload["native_generate_enabled"] is not True or payload["fallback_backend"] is not None:
        raise AssertionError("11.4 must use native C API generation with no fallback")
    if payload["prompt_hash"] != adpt_v1.prompt_sha256(payload["prompt"]):
        raise AssertionError("prompt hash mismatch")
    limits = payload["limits"]
    if limits["native_max_supported_tokens"] != runner.NATIVE_MAX_SUPPORTED_TOKENS:
        raise AssertionError("native max supported token limit mismatch")
    if limits["unbounded_token_stream"] is not False:
        raise AssertionError("11.4 must not allow an unbounded token stream")
    if payload["max_tokens"] <= 0 or payload["max_tokens"] > runner.NATIVE_MAX_SUPPORTED_TOKENS:
        raise AssertionError("top-level max token budget is not bounded")

    baseline_sources = payload["baseline_sources"]
    expected_sources = {
        "phase9_cli": "benchmarks/real_model_api_lora_runtime.json",
        "phase10_c_api_attach_detach": "benchmarks/inprocess_lora_attach_smoke.json",
        "phase11_native_generate": "benchmarks/c_api_backend_comparison.json",
    }
    if baseline_sources != expected_sources:
        raise AssertionError(f"baseline source mismatch: {baseline_sources}")

    threshold_policy = payload["threshold_policy"]
    if threshold_policy["path"] != "docs/native-generate-benchmark-guardrail.md":
        raise AssertionError("threshold policy doc path mismatch")
    if threshold_policy["mode"] != "baseline_recording_conservative":
        raise AssertionError("threshold policy mode mismatch")
    if threshold_policy["hard_fail_policy"] != list(runner.HARD_FAIL_POLICY):
        raise AssertionError("threshold hard fail policy mismatch")
    if threshold_policy["soft_thresholds"] != runner.SOFT_GUARDRAIL_THRESHOLDS:
        raise AssertionError("threshold soft policy mismatch")
    if payload["schema"]["path"] != "docs/native-generate-benchmark-guardrail.schema.json":
        raise AssertionError("schema path mismatch")
    if payload["schema"]["row_fields"] != list(runner.ROW_FIELDS):
        raise AssertionError("schema row_fields mismatch")

    validate_artifacts(payload)
    by_phase = validate_rows(payload)
    validate_current_run(payload, by_phase["phase11_c_api_native_generate_current"])
    validate_comparisons_and_guardrails(payload)
    if "current run does not invoke llama-cli" not in payload["timing_notes"]:
        raise AssertionError("timing_notes must state no llama-cli invocation for current run")


def validate_ephemeral_rerun(payload: dict[str, Any]) -> None:
    before = git_status_snapshot()
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryDirectory(prefix="flux-c-api-native-generate-guardrail-") as temp_dir:
        output = Path(temp_dir) / "guardrail.json"
        subprocess.check_call(
            [
                sys.executable,
                "flux/tests/run_llamacpp_c_api_native_generate_benchmark_guardrail.py",
                "--output",
                str(output),
                "--prompt",
                payload["prompt"],
                "--tokens",
                str(payload["max_tokens"]),
                "--ctx-size",
                str(payload["limits"]["requested_ctx_size"]),
                "--threads",
                str(payload["limits"]["requested_threads"]),
                "--timeout",
                str(payload["limits"]["timeout_s"]),
            ],
            cwd=ROOT,
            env=env,
            timeout=240,
        )
        validate_payload(load_json(output))
    after = git_status_snapshot()
    if after != before:
        raise AssertionError("11.4 validator changed repo status during ephemeral guardrail run")


def main() -> int:
    validate_source_markers()
    validate_schema_and_policy()
    validate_gate_entry()
    payload = load_json(BENCHMARK)
    validate_payload(payload)
    validate_ephemeral_rerun(payload)
    print("llama.cpp C API native generate benchmark guardrail validation ok")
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
        print(f"llama.cpp C API native generate benchmark guardrail validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
