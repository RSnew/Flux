#!/usr/bin/env python3
"""Validate Adapter Runtime C ABI header and minimal worker compilation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "flux" / "runtime"
HEADER = RUNTIME / "adapter_runtime_c_api.h"
WORKER = RUNTIME / "adapter_runtime_worker.c"
CMAKE = ROOT / "flux" / "CMakeLists.txt"


def validate_header_contract() -> None:
    text = HEADER.read_text(encoding="utf-8")
    required_terms = (
        "typedef struct flux_ar_model_handle flux_ar_model_handle",
        "typedef struct flux_ar_adapter_handle flux_ar_adapter_handle",
        "typedef struct flux_ar_model_open_request",
        "typedef struct flux_ar_adapter_open_request",
        "typedef struct flux_ar_attach_request",
        "typedef struct flux_ar_generate_request",
        "typedef struct flux_ar_response_json",
        "flux_ar_model_open",
        "flux_ar_adapter_open",
        "flux_ar_model_attach_adapter",
        "flux_ar_model_detach_adapter",
        "flux_ar_model_generate",
        "flux_ar_adapter_close",
        "flux_ar_response_json_free",
        'extern "C"',
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"C ABI header missing terms: {missing}")


def validate_cmake_target() -> None:
    text = CMAKE.read_text(encoding="utf-8")
    required_terms = (
        "add_executable(adapter_runtime_worker",
        "runtime/adapter_runtime_worker.c",
        "target_include_directories(adapter_runtime_worker",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"CMake target missing terms: {missing}")


def compile_and_run_worker() -> None:
    cc = os.environ.get("CC", "cc")
    with tempfile.TemporaryDirectory(prefix="adapter-runtime-c-abi-") as temp_dir:
        temp_root = Path(temp_dir)
        obj = temp_root / "adapter_runtime_worker.o"
        binary = temp_root / "adapter_runtime_worker"
        compile_flags = [
            cc,
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(RUNTIME),
        ]
        subprocess.check_call([*compile_flags, "-c", str(WORKER), "-o", str(obj)])
        subprocess.check_call([*compile_flags, str(WORKER), "-o", str(binary)])
        output = subprocess.check_output([str(binary), "abi-smoke"], text=True)

    response = json.loads(output)
    if response["ok"] is not True:
        raise AssertionError(f"C ABI worker smoke failed: {response}")
    if response["operation"] != "Model.generate":
        raise AssertionError(f"unexpected worker operation: {response}")
    if response["backend"] != "mock-adapter-runtime":
        raise AssertionError(f"unexpected worker backend: {response}")
    adpt_v1.validate_runtime_generate_response(response)
    attached = response["attached_adapters"]
    if [item["adapter_id"] for item in attached] != [
        "security_stable_v1",
        "code_candidate_v1",
    ]:
        raise AssertionError(f"C ABI worker should preserve two attached adapters: {response}")
    if "mock C ABI backend" not in response["text"]:
        raise AssertionError(f"worker output should identify mock C ABI backend: {response}")


def main() -> int:
    validate_header_contract()
    validate_cmake_target()
    compile_and_run_worker()
    print("adapter runtime C ABI validation ok")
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
    ) as exc:
        print(f"adapter runtime C ABI validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
