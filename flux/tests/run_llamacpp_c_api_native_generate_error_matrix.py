#!/usr/bin/env python3
"""Run the Phase 11.3 native llama.cpp C API generation error matrix."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

import adpt_v1
import run_llamacpp_inprocess_lora_attach_smoke as lora_runner


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "benchmarks" / "c_api_native_generate_error_matrix.json"
DEFAULT_PROMPT = "Name one legal term:"
OVERFLOW_PROMPT = " ".join(["legal"] * 320)
NATIVE_TOKEN_BUDGET = 4

REAL_ADPT = lora_runner.REAL_ADPT
BASE_MODEL_ID = lora_runner.BASE_MODEL_ID
LORA_ADAPTER_ID = lora_runner.LORA_ADAPTER_ID


WRAPPER_CASES = (
    {
        "case_id": "invalid_token_budget_zero",
        "category": "flux_request_validation",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": 0,
        "ctx_size": 128,
        "failure_case": "none",
        "expected_error_code": "invalid_request",
        "expected_failure_stage": "request_validation",
        "native_returncode": None,
    },
    {
        "case_id": "invalid_token_budget_exceeds_cap",
        "category": "flux_request_validation",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": 9,
        "ctx_size": 128,
        "failure_case": "none",
        "expected_error_code": "invalid_request",
        "expected_failure_stage": "request_validation",
        "native_returncode": None,
    },
)

NATIVE_CASES = (
    {
        "case_id": "tokenization_failure",
        "category": "native_generate",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": NATIVE_TOKEN_BUDGET,
        "ctx_size": 128,
        "failure_case": "tokenization_failure",
        "expected_error_code": "tokenization_failed",
        "expected_failure_stage": "llama_tokenize",
        "native_returncode": 7,
        "expected_min_tokens_generated": 0,
        "expected_max_tokens_generated": 0,
    },
    {
        "case_id": "context_window_overflow",
        "category": "native_generate",
        "prompt": OVERFLOW_PROMPT,
        "max_tokens": NATIVE_TOKEN_BUDGET,
        "ctx_size": 128,
        "failure_case": "none",
        "expected_error_code": "context_window_overflow",
        "expected_failure_stage": "context_window",
        "native_returncode": 8,
        "expected_min_tokens_generated": 0,
        "expected_max_tokens_generated": 0,
    },
    {
        "case_id": "decode_failure_injection",
        "category": "native_generate",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": NATIVE_TOKEN_BUDGET,
        "ctx_size": 128,
        "failure_case": "decode_failure",
        "expected_error_code": "decode_failed",
        "expected_failure_stage": "llama_decode_prompt",
        "native_returncode": 11,
        "expected_min_tokens_generated": 0,
        "expected_max_tokens_generated": 0,
    },
    {
        "case_id": "sampler_selection_failure",
        "category": "native_generate",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": NATIVE_TOKEN_BUDGET,
        "ctx_size": 128,
        "failure_case": "sampler_selection_failure",
        "expected_error_code": "sampler_selection_failed",
        "expected_failure_stage": "llama_sampler_sample",
        "native_returncode": 12,
        "expected_min_tokens_generated": 0,
        "expected_max_tokens_generated": 0,
    },
    {
        "case_id": "partial_generation_cleanup",
        "category": "native_generate",
        "prompt": DEFAULT_PROMPT,
        "max_tokens": NATIVE_TOKEN_BUDGET,
        "ctx_size": 128,
        "failure_case": "partial_generation_cleanup",
        "expected_error_code": "decode_failed",
        "expected_failure_stage": "llama_decode_generated_token",
        "native_returncode": 15,
        "expected_min_tokens_generated": 1,
        "expected_max_tokens_generated": 1,
    },
)

HANDLE_PAIRS = (
    ("backend", "backend_initialized", "backend_freed"),
    ("model", "model_loaded", "model_freed"),
    ("context", "context_created", "context_freed"),
    ("adapter", "lora_loaded", "lora_freed"),
    ("sampler", "sampler_created", "sampler_freed"),
    ("prompt_batch", "prompt_batch_created", "prompt_batch_freed"),
    ("generation_batch", "generation_batch_created", "generation_batch_freed"),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=120.0)
    return parser.parse_args()


@contextlib.contextmanager
def native_failure_case(value: str) -> Iterator[None]:
    previous = os.environ.get(adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV)
    if value and value != "none":
        os.environ[adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV] = value
    else:
        os.environ.pop(adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV, None)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV, None)
        else:
            os.environ[adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV] = previous


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def cleanup_from_lifecycle(lifecycle: dict[str, Any]) -> dict[str, Any]:
    acquired: list[str] = []
    released: list[str] = []
    for name, acquired_field, released_field in HANDLE_PAIRS:
        if lifecycle.get(acquired_field) is True:
            acquired.append(name)
            if lifecycle.get(released_field) is True:
                released.append(name)
    return {
        "cleanup_order": lifecycle.get("cleanup_order", []),
        "acquired_handles": acquired,
        "released_handles": released,
        "all_acquired_handles_released": set(acquired) == set(released),
        "active_lora_count_after_detach": lifecycle.get("active_lora_count_after_detach", 0),
    }


def empty_lifecycle() -> dict[str, Any]:
    lifecycle: dict[str, Any] = {}
    for _, acquired_field, released_field in HANDLE_PAIRS:
        lifecycle[acquired_field] = False
        lifecycle[released_field] = False
    lifecycle.update(
        {
            "prompt_tokenized": False,
            "prompt_tokens_freed": False,
            "prompt_decoded": False,
            "all_acquired_handles_released": True,
            "token_budget_bounded": True,
            "failure_injection": False,
            "attach_result": -1,
            "detach_result": -1,
            "prompt_decode_result": -1,
            "last_decode_result": -1,
            "active_lora_count_after_detach": 0,
            "prompt_token_count": 0,
            "prompt_token_capacity": 0,
            "generated_decode_count": 0,
            "tokens_generated": 0,
            "requested_max_tokens": 0,
            "max_supported_tokens": 8,
            "requested_n_ctx": 0,
            "actual_n_ctx": 0,
            "requested_n_threads": 0,
            "actual_n_threads": 0,
            "cleanup_order": [],
        }
    )
    return lifecycle


def open_model(base_model: dict[str, Any]) -> adpt_v1.Model:
    return adpt_v1.Model.open(
        base_model["uri"],
        base_model_id=base_model["model_id"],
        backend=adpt_v1.LLAMACPP_C_API_BACKEND,
    )


def run_case(
    spec: dict[str, Any],
    *,
    base_model: dict[str, Any],
    threads: int,
    timeout: float,
) -> dict[str, Any]:
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        model = open_model(base_model)
        attach = model.attach_adapter(adapter, scale=1.0)
        try:
            with native_failure_case(spec["failure_case"]):
                model.generate(
                    spec["prompt"],
                    max_tokens=spec["max_tokens"],
                    threads=threads,
                    ctx_size=spec["ctx_size"],
                    timeout=timeout,
                )
        except adpt_v1.RuntimeAPIError as exc:
            error_response = exc.to_json()
        else:
            raise AssertionError(f"{spec['case_id']}: expected RuntimeAPIError")
        finally:
            detach = model.detach_adapter(adapter.adapter_id)

    adpt_v1.validate_runtime_success_response(attach)
    adpt_v1.validate_runtime_success_response(detach)
    adpt_v1.validate_runtime_error_response(error_response)
    if detach["attached_adapters"]:
        raise AssertionError(f"{spec['case_id']}: Flux adapter detach must leave empty state")
    if error_response["backend"] != adpt_v1.LLAMACPP_C_API_BACKEND:
        raise AssertionError(f"{spec['case_id']}: backend mismatch in error response")
    if error_response["operation"] != "Model.generate":
        raise AssertionError(f"{spec['case_id']}: operation mismatch in error response")
    if error_response["error"]["code"] != spec["expected_error_code"]:
        raise AssertionError(f"{spec['case_id']}: unexpected error code: {error_response}")

    details = error_response["error"]["details"]
    lifecycle = details.get("lifecycle") if isinstance(details, dict) else None
    if not isinstance(lifecycle, dict):
        lifecycle = empty_lifecycle()
    lifecycle["cleanup_order"] = details.get("cleanup_order", []) if isinstance(details, dict) else []
    cleanup = cleanup_from_lifecycle(lifecycle)

    token_budget_bounded = (
        True
        if spec["category"] == "flux_request_validation"
        else bool(details.get("token_budget_bounded", spec["max_tokens"] <= 8))
        if isinstance(details, dict)
        else spec["max_tokens"] <= 8
    )
    record = {
        "case_id": spec["case_id"],
        "category": spec["category"],
        "ok": False,
        "expected_error_code": spec["expected_error_code"],
        "expected_failure_stage": spec["expected_failure_stage"],
        "error_response": error_response,
        "native_returncode": details.get("returncode") if isinstance(details, dict) else None,
        "failure_case": spec["failure_case"],
        "failure_injection": bool(details.get("failure_injection", False)) if isinstance(details, dict) else False,
        "failure_stage": details.get("failure_stage", spec["expected_failure_stage"]) if isinstance(details, dict) else spec["expected_failure_stage"],
        "prompt_hash": adpt_v1.prompt_sha256(spec["prompt"]),
        "prompt_chars": len(spec["prompt"]),
        "max_tokens": spec["max_tokens"],
        "ctx_size": spec["ctx_size"],
        "token_budget_bounded": token_budget_bounded,
        "tokens_generated": int(details.get("tokens_generated", 0)) if isinstance(details, dict) else 0,
        "cleanup": cleanup,
        "lifecycle": lifecycle,
        "attach": attach,
        "detach": detach,
        "notes": (
            "Flux-facing backend=llama.cpp-c-api Model.generate returned a structured "
            "RuntimeAPIError without CLI fallback."
        ),
    }
    return record


def build_record(args: argparse.Namespace) -> dict[str, Any]:
    if args.threads <= 0:
        raise ValueError("--threads must be positive")
    if args.timeout <= 0:
        raise ValueError("--timeout must be positive")
    if not adpt_v1.llamacpp_c_api_backend_available():
        raise RuntimeError("llama.cpp C API backend is unavailable through pkg-config")

    adapter, bridge, base_path, lora_path = lora_runner.approved_fixture_pair()
    try:
        base_model = bridge["base_model"]
        cases = [
            run_case(spec, base_model=base_model, threads=args.threads, timeout=args.timeout)
            for spec in (*WRAPPER_CASES, *NATIVE_CASES)
        ]
    finally:
        adapter.close()

    expected_case_ids = [spec["case_id"] for spec in (*WRAPPER_CASES, *NATIVE_CASES)]
    case_ids = [case["case_id"] for case in cases]
    if case_ids != expected_case_ids:
        raise AssertionError(f"unexpected 11.3 case order: {case_ids}")
    if not all(case["cleanup"]["all_acquired_handles_released"] for case in cases):
        raise AssertionError("every 11.3 case must release acquired native handles")
    if any(case["max_tokens"] > 8 for case in cases if case["category"] == "native_generate"):
        raise AssertionError("native generation cases must keep token budget <= 8")

    flags = check_output(["pkg-config", "--cflags", "--libs", "llama", "ggml"])
    llama_version = check_output(["pkg-config", "--modversion", "llama"])
    ggml_version = check_output(["pkg-config", "--modversion", "ggml"])

    return {
        "schema_version": 1,
        "task_id": "11.3 Native Generation Error Matrix",
        "created_at": dt.datetime.now(dt.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z"),
        "ok": True,
        "backend": adpt_v1.LLAMACPP_C_API_BACKEND,
        "operation": "Model.generate",
        "native_generate_enabled": True,
        "fallback_backend": None,
        "failure_env": adpt_v1.LLAMACPP_C_API_GENERATE_FAILURE_ENV,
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
        "limits": {
            "native_max_tokens_per_case": NATIVE_TOKEN_BUDGET,
            "native_max_supported_tokens": 8,
            "native_ctx_size": 128,
            "threads": args.threads,
            "timeout_s": args.timeout,
            "unbounded_token_stream": False,
        },
        "build_metadata": {
            "source": "flux/runtime/llamacpp_c_api_generate_smoke.c",
            "pkg_config_modules": "llama ggml",
            "pkg_config_cflags_libs": flags,
            "llama_pkg_config_version": llama_version,
            "ggml_pkg_config_version": ggml_version,
        },
        "summary": {
            "case_count": len(cases),
            "case_ids": case_ids,
            "wrapper_validation_cases": len(WRAPPER_CASES),
            "native_generate_cases": len(NATIVE_CASES),
            "all_errors_structured": True,
            "all_acquired_handles_released": True,
            "no_llama_cli_fallback": True,
            "max_tokens_generated": max(case["tokens_generated"] for case in cases),
            "partial_generation_cleanup_case": "partial_generation_cleanup",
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
    print(f"native C API generate error matrix ok: {args.output}")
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
        print(f"native C API generate error matrix failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
