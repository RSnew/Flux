#!/usr/bin/env python3
"""Run the Phase 10.6 llama.cpp C API runtime negative-path matrix."""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_c_api_error_matrix.c"
DEFAULT_OUTPUT = ROOT / "benchmarks" / "c_api_runtime_error_matrix.json"
BUILD_DIR_ENV = "LLAMACPP_C_API_ERROR_MATRIX_BUILD_DIR"
BIN_NAME = "llamacpp_c_api_error_matrix"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)

BASE_MODEL_ID = "tinyllama-1.1b-chat-v1.0.Q2_K"
LORA_ADAPTER_ID = "law_tinyllama_real_lora_v1"

PRECHECK_CASES = (
    "missing_base_file",
    "missing_lora_file",
    "wrong_lora_sha256",
    "wrong_base_sha256",
    "incompatible_base_id",
)
NATIVE_CASES = (
    "failed_context_creation",
    "failed_lora_attach",
    "double_detach_free_guardrails",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--ctx-size", type=int, default=128)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120.0)
    return parser.parse_args()


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def path_is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def approved_model_path(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if str(resolved).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"model fixture path is on system data volume: {resolved}")
    roots = [root.resolve() for root in adpt_v1.APPROVED_MODEL_FIXTURE_ROOTS if root.exists()]
    if not any(path_is_within(resolved, root) or resolved == root for root in roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {resolved}")
    return resolved


def approved_fixture_paths() -> tuple[Path, Path, Path]:
    fixture_root = validate_real_llama_fixture_pair.approved_fixture_root()
    validate_real_llama_fixture_pair.validate_files(fixture_root)
    base_path = approved_model_path(
        fixture_root / "base" / "tinyllama-1.1b-chat-v1.0.Q2_K.gguf"
    )
    lora_path = approved_model_path(
        fixture_root / "lora" / "Bob-tinyllma-law-lora-f16.gguf"
    )
    return fixture_root.resolve(), base_path, lora_path


def real_bridge() -> dict[str, Any]:
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        if adapter.adapter_id != LORA_ADAPTER_ID:
            raise AssertionError(f"unexpected real adapter id: {adapter.adapter_id}")
        if adapter.runtime_bridge is None:
            raise AssertionError("real ADPT fixture must expose runtime_bridge")
        return copy.deepcopy(adapter.runtime_bridge)


def modified_adapter(bridge: dict[str, Any]) -> adpt_v1.Adapter:
    adapter = adpt_v1.Adapter.open(REAL_ADPT)
    adapter.runtime_bridge = copy.deepcopy(bridge)
    return adapter


def open_c_api_model(
    bridge: dict[str, Any],
    *,
    base_model_id: str | None = None,
    base_path: str | Path | None = None,
) -> adpt_v1.Model:
    base_model = bridge["base_model"]
    return adpt_v1.Model.open(
        base_model["uri"] if base_path is None else base_path,
        base_model_id=base_model["model_id"] if base_model_id is None else base_model_id,
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
    )


def empty_native_lifecycle() -> dict[str, Any]:
    return {
        "backend_initialized": False,
        "backend_freed": False,
        "model_loaded": False,
        "model_freed": False,
        "context_create_attempted": False,
        "context_created": False,
        "context_freed": False,
        "lora_load_attempted": False,
        "lora_loaded": False,
        "lora_attach_attempted": False,
        "lora_attach_native_call_attempted": False,
        "lora_attach_succeeded": False,
        "lora_detach_attempted": False,
        "lora_detached": False,
        "second_detach_attempted": False,
        "second_detach_guarded": False,
        "adapter_freed": False,
        "adapter_double_free_guarded": False,
        "context_double_free_guarded": False,
        "model_double_free_guarded": False,
        "backend_double_free_guarded": False,
        "attach_result": -1,
        "detach_result": -1,
        "second_detach_result": -1,
        "active_lora_count_after_cleanup": 0,
        "tokens_generated": 0,
    }


def cleanup_record(lifecycle: dict[str, Any], cleanup_order: list[str]) -> dict[str, Any]:
    acquired: list[str] = []
    released: list[str] = []
    if lifecycle["backend_initialized"]:
        acquired.append("backend")
        if lifecycle["backend_freed"]:
            released.append("backend")
    if lifecycle["model_loaded"]:
        acquired.append("model")
        if lifecycle["model_freed"]:
            released.append("model")
    if lifecycle["context_created"]:
        acquired.append("context")
        if lifecycle["context_freed"]:
            released.append("context")
    if lifecycle["lora_loaded"]:
        acquired.append("lora_adapter")
        if lifecycle["adapter_freed"]:
            released.append("lora_adapter")
    return {
        "cleanup_order": cleanup_order,
        "acquired_handles": acquired,
        "released_handles": released,
        "all_acquired_handles_released": set(acquired) == set(released),
        "double_detach_guarded": lifecycle["second_detach_guarded"],
        "double_free_guarded": (
            lifecycle["adapter_double_free_guarded"]
            and lifecycle["context_double_free_guarded"]
            and lifecycle["model_double_free_guarded"]
            and lifecycle["backend_double_free_guarded"]
        ),
    }


def precheck_case_record(
    case_id: str,
    action: Callable[[], None],
    *,
    expected_code: str,
    expected_operation: str = "Model.attach_adapter",
) -> dict[str, Any]:
    try:
        action()
    except adpt_v1.RuntimeAPIError as exc:
        response = exc.to_json()
    else:
        raise AssertionError(f"{case_id}: expected RuntimeAPIError {expected_code}")

    adpt_v1.validate_runtime_error_response(response)
    if response["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError(f"{case_id}: expected C API backend error: {response}")
    if response["operation"] != expected_operation:
        raise AssertionError(f"{case_id}: expected operation {expected_operation}: {response}")
    if response["error"]["code"] != expected_code:
        raise AssertionError(f"{case_id}: expected {expected_code}, got {response}")

    lifecycle = empty_native_lifecycle()
    cleanup = cleanup_record(lifecycle, [])
    return {
        "case_id": case_id,
        "category": "pre_native_validation",
        "ok": False,
        "expected_error_code": expected_code,
        "error_response": response,
        "native_returncode": None,
        "command": [],
        "lifecycle": lifecycle,
        "cleanup": cleanup,
        "notes": "Rejected before llama.cpp native handles were acquired.",
    }


def run_precheck_cases(bridge: dict[str, Any], fixture_root: Path) -> list[dict[str, Any]]:
    missing_base = fixture_root / "base" / "missing-base-for-10-6.gguf"
    missing_lora = fixture_root / "lora" / "missing-lora-for-10-6.gguf"
    records: list[dict[str, Any]] = []

    def missing_base_file() -> None:
        mutated = copy.deepcopy(bridge)
        mutated["base_model"]["uri"] = str(missing_base)
        with modified_adapter(mutated) as adapter:
            open_c_api_model(mutated, base_path=missing_base).attach_adapter(adapter)

    records.append(
        precheck_case_record(
            "missing_base_file",
            missing_base_file,
            expected_code="artifact_not_found",
        )
    )

    def missing_lora_file() -> None:
        mutated = copy.deepcopy(bridge)
        mutated["uri"] = str(missing_lora)
        with modified_adapter(mutated) as adapter:
            open_c_api_model(bridge).attach_adapter(adapter)

    records.append(
        precheck_case_record(
            "missing_lora_file",
            missing_lora_file,
            expected_code="artifact_not_found",
        )
    )

    def wrong_lora_sha256() -> None:
        mutated = copy.deepcopy(bridge)
        mutated["sha256"] = "0" * 64
        with modified_adapter(mutated) as adapter:
            open_c_api_model(bridge).attach_adapter(adapter)

    records.append(
        precheck_case_record(
            "wrong_lora_sha256",
            wrong_lora_sha256,
            expected_code="artifact_hash_mismatch",
        )
    )

    def wrong_base_sha256() -> None:
        mutated = copy.deepcopy(bridge)
        mutated["base_model"]["sha256"] = "0" * 64
        with modified_adapter(mutated) as adapter:
            open_c_api_model(bridge).attach_adapter(adapter)

    records.append(
        precheck_case_record(
            "wrong_base_sha256",
            wrong_base_sha256,
            expected_code="artifact_hash_mismatch",
        )
    )

    def incompatible_base_id() -> None:
        with modified_adapter(bridge) as adapter:
            open_c_api_model(bridge, base_model_id="tinyllama-wrong-base").attach_adapter(adapter)

    records.append(
        precheck_case_record(
            "incompatible_base_id",
            incompatible_base_id,
            expected_code="incompatible_adapter",
        )
    )

    return records


def resolve_build_dir() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    override = os.environ.get(BUILD_DIR_ENV)
    if override:
        build_dir = Path(override).expanduser()
        if not build_dir.is_absolute():
            build_dir = (ROOT / build_dir).resolve()
        return build_dir, None
    temp_build_dir = tempfile.TemporaryDirectory(prefix="flux-llamacpp-c-api-errors-")
    return Path(temp_build_dir.name), temp_build_dir


def compile_matrix(*, flags: str, build_dir: Path) -> Path:
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = build_dir / BIN_NAME
    command = [
        os.environ.get("CC", "cc"),
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        str(SOURCE),
        *shlex.split(flags),
        "-o",
        str(binary),
    ]
    subprocess.check_call(command, cwd=ROOT)
    return binary


def matrix_env(llama_prefix: str, ggml_prefix: str) -> dict[str, str]:
    env = os.environ.copy()
    lib_dirs = [str(Path(llama_prefix) / "lib"), str(Path(ggml_prefix) / "lib")]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return env


def parse_matrix_output(output: str) -> dict[str, str]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0] != "llamacpp_c_api_error_matrix failed":
        raise AssertionError(f"unexpected C API error matrix header: {output[-2000:]}")
    parsed: dict[str, str] = {}
    for line in lines[1:]:
        if "=" not in line:
            raise AssertionError(f"unexpected C API error matrix line: {line}")
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def parsed_bool(parsed: dict[str, str], field: str) -> bool:
    if field not in parsed:
        raise AssertionError(f"C API error output missing {field}")
    if parsed[field] not in {"0", "1"}:
        raise AssertionError(f"C API error output {field} must be 0 or 1: {parsed[field]}")
    return parsed[field] == "1"


def parsed_int(parsed: dict[str, str], field: str) -> int:
    if field not in parsed:
        raise AssertionError(f"C API error output missing {field}")
    return int(parsed[field])


def parsed_cleanup_order(parsed: dict[str, str]) -> list[str]:
    value = parsed.get("cleanup_order", "")
    return [item for item in value.split(",") if item]


def lifecycle_from_parsed(parsed: dict[str, str]) -> dict[str, Any]:
    bool_fields = (
        "backend_initialized",
        "backend_freed",
        "model_loaded",
        "model_freed",
        "context_create_attempted",
        "context_created",
        "context_freed",
        "lora_load_attempted",
        "lora_loaded",
        "lora_attach_attempted",
        "lora_attach_native_call_attempted",
        "lora_attach_succeeded",
        "lora_detach_attempted",
        "lora_detached",
        "second_detach_attempted",
        "second_detach_guarded",
        "adapter_freed",
        "adapter_double_free_guarded",
        "context_double_free_guarded",
        "model_double_free_guarded",
        "backend_double_free_guarded",
    )
    lifecycle: dict[str, Any] = {field: parsed_bool(parsed, field) for field in bool_fields}
    for field in (
        "attach_result",
        "detach_result",
        "second_detach_result",
        "active_lora_count_after_cleanup",
        "tokens_generated",
    ):
        lifecycle[field] = parsed_int(parsed, field)
    return lifecycle


def timing_from_parsed(parsed: dict[str, str]) -> dict[str, float]:
    fields = (
        "ggml_backend_load_all_us",
        "backend_init_us",
        "model_load_us",
        "context_init_us",
        "lora_load_us",
        "lora_attach_us",
        "lora_detach_us",
        "adapter_free_us",
        "context_free_us",
        "model_free_us",
        "backend_free_us",
        "total_us",
    )
    return {field.replace("_us", "_ms"): round(parsed_int(parsed, field) / 1000.0, 6) for field in fields}


def metrics_from_parsed(parsed: dict[str, str], base_path: Path, lora_path: Path) -> dict[str, Any]:
    rss_fields = (
        "rss_before_bytes",
        "rss_after_model_load_bytes",
        "rss_after_context_init_bytes",
        "rss_after_lora_load_bytes",
        "rss_after_lora_attach_bytes",
        "rss_after_cleanup_bytes",
        "max_rss_bytes",
    )
    metrics: dict[str, Any] = {
        field: parsed_int(parsed, field) for field in rss_fields
    }
    metrics["mapped_bytes"] = base_path.stat().st_size + lora_path.stat().st_size
    metrics["mapped_mib"] = adpt_v1.bytes_to_mib(metrics["mapped_bytes"])
    metrics["rss_mib"] = adpt_v1.bytes_to_mib(max(metrics[field] for field in rss_fields))
    return metrics


def native_error_response(parsed: dict[str, str], case_id: str, lifecycle: dict[str, Any], cleanup: dict[str, Any]) -> dict[str, Any]:
    response = adpt_v1.runtime_error_response(
        operation=parsed["operation"],
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        code=parsed["error_code"],
        message=parsed["message"],
        retryable=False,
        details={
            "case_id": case_id,
            "return_code": parsed_int(parsed, "return_code"),
            "failure_injection": parsed_bool(parsed, "failure_injection"),
            "failure_stage": parsed.get("failure_stage", "none"),
            "acquired_handles": cleanup["acquired_handles"],
            "released_handles": cleanup["released_handles"],
            "all_acquired_handles_released": cleanup["all_acquired_handles_released"],
            "active_lora_count_after_cleanup": lifecycle["active_lora_count_after_cleanup"],
            "tokens_generated": lifecycle["tokens_generated"],
        },
    )
    adpt_v1.validate_runtime_error_response(response)
    return response


def run_native_case(
    *,
    binary: Path,
    case_id: str,
    base_path: Path,
    lora_path: Path,
    ctx_size: int,
    threads: int,
    timeout: float,
    env: dict[str, str],
) -> dict[str, Any]:
    command = [
        str(binary),
        case_id,
        str(base_path),
        str(lora_path),
        str(ctx_size),
        str(threads),
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        check=False,
    )
    parsed = parse_matrix_output(completed.stdout)
    parsed_return = parsed_int(parsed, "return_code")
    if completed.returncode != parsed_return:
        raise AssertionError(
            f"{case_id}: process return code {completed.returncode} != parsed return {parsed_return}"
        )
    if parsed["case_id"] != case_id:
        raise AssertionError(f"{case_id}: parsed case mismatch: {parsed['case_id']}")

    lifecycle = lifecycle_from_parsed(parsed)
    cleanup = cleanup_record(lifecycle, parsed_cleanup_order(parsed))
    response = native_error_response(parsed, case_id, lifecycle, cleanup)
    return {
        "case_id": case_id,
        "category": "native_lifecycle",
        "ok": False,
        "expected_error_code": response["error"]["code"],
        "error_response": response,
        "native_returncode": completed.returncode,
        "command": command,
        "lifecycle": lifecycle,
        "cleanup": cleanup,
        "timing_ms": timing_from_parsed(parsed),
        "metrics": metrics_from_parsed(parsed, base_path, lora_path),
        "stderr_excerpt": completed.stderr[-2000:],
        "native_stdout": completed.stdout,
        "notes": (
            "Native C API path used deterministic failure injection for context/attach "
            "failure cases and wrapper guardrails for double detach/free checks."
        ),
    }


def run_native_cases(
    *,
    base_path: Path,
    lora_path: Path,
    ctx_size: int,
    threads: int,
    timeout: float,
    flags: str,
    llama_prefix: str,
    ggml_prefix: str,
) -> list[dict[str, Any]]:
    build_dir, temp_build_dir = resolve_build_dir()
    try:
        binary = compile_matrix(flags=flags, build_dir=build_dir)
        env = matrix_env(llama_prefix, ggml_prefix)
        return [
            run_native_case(
                binary=binary,
                case_id=case_id,
                base_path=base_path,
                lora_path=lora_path,
                ctx_size=ctx_size,
                threads=threads,
                timeout=timeout,
                env=env,
            )
            for case_id in NATIVE_CASES
        ]
    finally:
        if temp_build_dir is not None:
            temp_build_dir.cleanup()


def build_record(args: argparse.Namespace) -> dict[str, Any]:
    if args.ctx_size <= 0:
        raise ValueError("--ctx-size must be positive")
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")

    fixture_root, base_path, lora_path = approved_fixture_paths()
    bridge = real_bridge()
    llama_version = check_output(["pkg-config", "--modversion", "llama"])
    ggml_version = check_output(["pkg-config", "--modversion", "ggml"])
    flags = check_output(["pkg-config", "--cflags", "--libs", "llama", "ggml"])
    llama_prefix = check_output(["pkg-config", "--variable=prefix", "llama"])
    ggml_prefix = check_output(["pkg-config", "--variable=prefix", "ggml"])

    cases = [
        *run_precheck_cases(bridge, fixture_root),
        *run_native_cases(
            base_path=base_path,
            lora_path=lora_path,
            ctx_size=args.ctx_size,
            threads=args.threads,
            timeout=args.timeout,
            flags=flags,
            llama_prefix=llama_prefix,
            ggml_prefix=ggml_prefix,
        ),
    ]
    case_ids = [case["case_id"] for case in cases]
    if case_ids != [*PRECHECK_CASES, *NATIVE_CASES]:
        raise AssertionError(f"unexpected C API error matrix case order: {case_ids}")
    if not all(case["cleanup"]["all_acquired_handles_released"] for case in cases):
        raise AssertionError("every C API error case must release acquired native handles")

    return {
        "schema_version": 1,
        "task_id": "10.6 C API Runtime Error Matrix",
        "created_at": dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "ok": True,
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "fixture_root": str(fixture_root),
        "base_model": {
            "path": str(base_path),
            "bytes": base_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(base_path),
            "model_id": BASE_MODEL_ID,
        },
        "lora_adapter": {
            "path": str(lora_path),
            "bytes": lora_path.stat().st_size,
            "sha256": adpt_v1.sha256_file(lora_path),
            "adapter_id": LORA_ADAPTER_ID,
        },
        "adapter_package": {
            "path": str(REAL_ADPT),
            "bytes": REAL_ADPT.stat().st_size,
            "sha256": adpt_v1.sha256_file(REAL_ADPT),
            "adapter_id": LORA_ADAPTER_ID,
            "runtime_bridge": bridge,
        },
        "build_metadata": {
            "source": "flux/runtime/llamacpp_c_api_error_matrix.c",
            "cc": os.environ.get("CC", "cc"),
            "c_standard": "c11",
            "pkg_config_modules": "llama ggml",
            "pkg_config_cflags_libs": flags,
            "llama_pkg_config_version": llama_version,
            "ggml_pkg_config_version": ggml_version,
            "llama_prefix": llama_prefix,
            "ggml_prefix": ggml_prefix,
        },
        "summary": {
            "case_count": len(cases),
            "pre_native_validation_cases": len(PRECHECK_CASES),
            "native_lifecycle_cases": len(NATIVE_CASES),
            "case_ids": case_ids,
            "all_errors_structured": True,
            "all_acquired_handles_released": True,
            "tokens_generated": 0,
        },
        "cases": cases,
    }


def main() -> int:
    args = parse_args()
    record = build_record(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(record, indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    print(f"llama.cpp C API error matrix ok: {args.output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        json.JSONDecodeError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"llama.cpp C API error matrix failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
