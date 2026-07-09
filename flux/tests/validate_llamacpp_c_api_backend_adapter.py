#!/usr/bin/env python3
"""Validate the Phase 11.2 llama.cpp C API native generate backend comparison."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = ROOT / "benchmarks" / "c_api_backend_comparison.json"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise AssertionError(f"missing 11.2 C API backend comparison JSON: {path}")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError("11.2 comparison JSON must be an object")
    return payload


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing fields: {missing}")


def approved_model_fixture_path(path_text: str) -> Path:
    path = Path(path_text).resolve()
    if str(path).startswith("/System/Volumes/Data/"):
        raise AssertionError(f"path is on system data volume: {path}")
    roots = [
        root.resolve()
        for root in validate_real_llama_fixture_pair.APPROVED_ROOTS
        if root.exists()
    ]
    if not any(str(path).startswith(str(root) + "/") or path == root for root in roots):
        raise AssertionError(f"path is outside approved model-fixtures roots: {path}")
    return path


def command_value(command: list[str], flag: str) -> str:
    try:
        index = command.index(flag)
    except ValueError as exc:
        raise AssertionError(f"command missing flag {flag}: {command}") from exc
    try:
        return command[index + 1]
    except IndexError as exc:
        raise AssertionError(f"command flag {flag} missing value: {command}") from exc


def validate_fallback_command(detail: dict[str, Any], payload: dict[str, Any]) -> None:
    command = detail["command"]
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise AssertionError("fallback command must be an array of strings")
    required_flags = (
        "--mmap",
        "--lora",
        "--single-turn",
        "--offline",
        "--no-warmup",
        "--simple-io",
        "--no-display-prompt",
    )
    missing = [flag for flag in required_flags if flag not in command]
    if missing:
        raise AssertionError(f"fallback command missing flags {missing}: {command}")
    if command_value(command, "-m") != payload["base_model"]["path"]:
        raise AssertionError("fallback command base path mismatch")
    if command_value(command, "--lora") != payload["lora_adapter"]["path"]:
        raise AssertionError("fallback command LoRA path mismatch")
    if command_value(command, "-p") != payload["prompt"]:
        raise AssertionError("fallback command prompt mismatch")
    if command_value(command, "-n") != str(payload["max_tokens"]):
        raise AssertionError("fallback command token count mismatch")


def validate_model_api(payload: dict[str, Any]) -> None:
    model_api = payload["model_api"]
    for backend in (adpt_v1.LLAMACPP_CLI_BACKEND, adpt_v1.LLAMACPP_C_API_BACKEND):
        api = model_api[backend]
        require_fields(api, ("open", "attach", "generate", "detach"), f"model_api.{backend}")
        if api["open"]["backend"] != backend:
            raise AssertionError(f"{backend} open backend mismatch")
        adpt_v1.validate_runtime_success_response(api["attach"])
        adpt_v1.validate_runtime_generate_response(api["generate"])
        adpt_v1.validate_runtime_success_response(api["detach"])
        if not api["attach"]["attached_adapters"]:
            raise AssertionError(f"{backend} attach response must include the Law LoRA adapter")
        if not api["generate"]["attached_adapters"]:
            raise AssertionError(f"{backend} generate response must preserve attached state")
        if api["detach"]["attached_adapters"]:
            raise AssertionError(f"{backend} detach must leave no attached adapters")
        if api["generate"]["backend"] != backend:
            raise AssertionError(f"{backend} generate response backend mismatch")
        if api["generate"]["prompt_hash"] != payload["prompt_hash"]:
            raise AssertionError(f"{backend} generate prompt hash mismatch")

    cli_generate = model_api[adpt_v1.LLAMACPP_CLI_BACKEND]["generate"]
    c_api_generate = model_api[adpt_v1.LLAMACPP_C_API_BACKEND]["generate"]
    if "llama_cpp_cli" not in cli_generate:
        raise AssertionError("CLI generate response must include llama_cpp_cli detail")
    if "llama_cpp_c_api" not in c_api_generate:
        raise AssertionError("C API generate response must include llama_cpp_c_api native detail")
    if "llama_cpp_cli" in c_api_generate:
        raise AssertionError("C API generate response must not include llama_cpp_cli detail")

    c_api_detail = c_api_generate["llama_cpp_c_api"]
    if c_api_detail["native_generate_enabled"] is not True:
        raise AssertionError("C API native generation must be enabled in 11.2")
    if c_api_detail["attach_detach_capable"] is not True:
        raise AssertionError("C API backend must be marked attach/detach capable")
    if c_api_detail["fallback_backend"] is not None:
        raise AssertionError("C API generate fallback backend must be null")
    if c_api_detail["fallback_reason"] is not None:
        raise AssertionError("C API generate fallback reason must be null")
    if "fallback_generate" in c_api_detail:
        raise AssertionError("C API generate detail must not include fallback_generate")
    if c_api_detail["generated_tokens"] <= 0 or c_api_detail["generated_tokens"] > payload["max_tokens"]:
        raise AssertionError("C API native generated token count must be positive and bounded")
    native_command = c_api_detail["native_command"]
    if not isinstance(native_command, list) or any("llama-cli" in item for item in native_command):
        raise AssertionError(f"C API native command must not call llama-cli: {native_command}")
    if c_api_detail["model_use_mmap"] is not True:
        raise AssertionError("C API native generation must use mmap")
    if c_api_detail["model_use_mlock"] is not False:
        raise AssertionError("C API native generation must keep mlock disabled")
    if c_api_detail["model_n_gpu_layers"] != 0:
        raise AssertionError("C API native generation must run with n_gpu_layers=0 for this smoke")
    validate_fallback_command(cli_generate["llama_cpp_cli"], payload)


def validate_benchmarks(payload: dict[str, Any]) -> None:
    benchmarks = payload["benchmarks"]
    for backend in (adpt_v1.LLAMACPP_CLI_BACKEND, adpt_v1.LLAMACPP_C_API_BACKEND):
        benchmark = benchmarks[backend]
        adpt_v1.validate_benchmark_v1_record(benchmark)
        if benchmark["backend"] != backend:
            raise AssertionError(f"{backend} benchmark backend mismatch")
        if benchmark["adapter"] != "law_tinyllama_real_lora_v1":
            raise AssertionError(f"{backend} benchmark adapter mismatch")
        if benchmark["base_model_id"] != payload["base_model"]["model_id"]:
            raise AssertionError(f"{backend} benchmark base_model_id mismatch")
        if benchmark["prompt_hash"] != payload["prompt_hash"]:
            raise AssertionError(f"{backend} benchmark prompt_hash mismatch")
        if benchmark["ok"] is not True:
            raise AssertionError(f"{backend} benchmark must be ok")
        for field in ("first_token_ms", "generate_ms", "rss_mib", "mapped_mib"):
            if benchmark[field] <= 0:
                raise AssertionError(f"{backend} benchmark {field} must be positive")


def validate_paths(payload: dict[str, Any]) -> None:
    fixture_root = validate_real_llama_fixture_pair.approved_fixture_root()
    validate_real_llama_fixture_pair.validate_files(fixture_root)
    base_path = approved_model_fixture_path(payload["base_model"]["path"])
    lora_path = approved_model_fixture_path(payload["lora_adapter"]["path"])
    if base_path != (fixture_root / "base" / "tinyllama-1.1b-chat-v1.0.Q2_K.gguf").resolve():
        raise AssertionError("base model path mismatch")
    if lora_path != (fixture_root / "lora" / "Bob-tinyllma-law-lora-f16.gguf").resolve():
        raise AssertionError("LoRA path mismatch")
    if base_path.stat().st_size != payload["base_model"]["bytes"]:
        raise AssertionError("base model byte count mismatch")
    if lora_path.stat().st_size != payload["lora_adapter"]["bytes"]:
        raise AssertionError("LoRA byte count mismatch")
    if adpt_v1.sha256_file(base_path) != payload["base_model"]["sha256"]:
        raise AssertionError("base model sha256 mismatch")
    if adpt_v1.sha256_file(lora_path) != payload["lora_adapter"]["sha256"]:
        raise AssertionError("LoRA sha256 mismatch")
    if Path(payload["adapter_package"]["path"]).resolve() != REAL_ADPT.resolve():
        raise AssertionError("ADPT package path mismatch")
    if payload["adapter_package"]["bytes"] != REAL_ADPT.stat().st_size:
        raise AssertionError("ADPT package byte count mismatch")
    if payload["adapter_package"]["sha256"] != adpt_v1.sha256_file(REAL_ADPT):
        raise AssertionError("ADPT package sha256 mismatch")


def validate_direct_c_api_attach_detach_path() -> None:
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        if adapter.runtime_bridge is None:
            raise AssertionError("real ADPT fixture must expose runtime_bridge")
        base_model = adapter.runtime_bridge["base_model"]
        model = adpt_v1.Model.open(
            base_model["uri"],
            base_model_id=base_model["model_id"],
            backend=adpt_v1.LLAMACPP_C_API_BACKEND,
        )
        attach = model.attach_adapter(adapter, scale=1.0)
        adpt_v1.validate_runtime_success_response(attach)
        detach = model.detach_adapter(adapter.adapter_id)
        adpt_v1.validate_runtime_success_response(detach)
        if detach["attached_adapters"]:
            raise AssertionError("direct C API detach path must leave no attached adapters")


def validate_payload(payload: dict[str, Any]) -> None:
    require_fields(
        payload,
        (
            "schema_version",
            "task_id",
            "created_at",
            "ok",
            "prompt",
            "prompt_hash",
            "max_tokens",
            "llama_cli_path",
            "llama_cli_version",
            "base_model",
            "adapter_package",
            "lora_adapter",
            "backend_capabilities",
            "model_api",
            "generated_text",
            "metrics",
            "runtime_flags",
            "benchmarks",
            "detach_semantics",
            "c_api_generate",
            "timing_notes",
        ),
        "payload",
    )
    if payload["schema_version"] != 1:
        raise AssertionError("schema_version must be 1")
    if payload["task_id"] != "11.2 Flux C API Native Generate Backend":
        raise AssertionError(f"unexpected task_id: {payload['task_id']}")
    if payload["ok"] is not True:
        raise AssertionError("11.2 comparison must be ok")
    if payload["prompt_hash"] != adpt_v1.prompt_sha256(payload["prompt"]):
        raise AssertionError("prompt_hash mismatch")

    required_backends = {adpt_v1.LLAMACPP_CLI_BACKEND, adpt_v1.LLAMACPP_C_API_BACKEND}
    for field in ("backend_capabilities", "model_api", "generated_text", "metrics", "runtime_flags", "benchmarks"):
        if set(payload[field]) != required_backends:
            raise AssertionError(f"{field} must contain exactly CLI and C API backends")

    c_api_capabilities = payload["backend_capabilities"][adpt_v1.LLAMACPP_C_API_BACKEND]
    if c_api_capabilities["generate"] is not True:
        raise AssertionError("C API backend capability must mark native generate true in 11.2")
    if c_api_capabilities["native_generate_enabled"] is not True:
        raise AssertionError("C API capability native_generate_enabled mismatch")
    if c_api_capabilities["fallback_backend"] is not None:
        raise AssertionError("C API capability fallback backend must be null")
    if c_api_capabilities["process_backend"] is not False:
        raise AssertionError("C API native generation must not be a process backend")
    for field in ("open", "attach_adapter", "detach_adapter"):
        if c_api_capabilities[field] is not True:
            raise AssertionError(f"C API capability {field} must be true")

    validate_paths(payload)
    validate_model_api(payload)
    validate_benchmarks(payload)
    cli_flags = payload["runtime_flags"][adpt_v1.LLAMACPP_CLI_BACKEND]
    c_api_flags = payload["runtime_flags"][adpt_v1.LLAMACPP_C_API_BACKEND]
    if cli_flags != {"use_mmap": True, "use_mlock": False, "n_gpu_layers": None}:
        raise AssertionError(f"unexpected CLI runtime flags: {cli_flags}")
    if c_api_flags != {"use_mmap": True, "use_mlock": False, "n_gpu_layers": 0}:
        raise AssertionError(f"unexpected C API runtime flags: {c_api_flags}")
    if payload["detach_semantics"][adpt_v1.LLAMACPP_CLI_BACKEND] != []:
        raise AssertionError("CLI detach state must be empty")
    if payload["detach_semantics"][adpt_v1.LLAMACPP_C_API_BACKEND] != []:
        raise AssertionError("C API detach state must be empty")
    if payload["detach_semantics"]["identical_empty_state"] is not True:
        raise AssertionError("detach semantics must record identical empty state")
    if payload["c_api_generate"] != payload["model_api"][adpt_v1.LLAMACPP_C_API_BACKEND]["generate"]["llama_cpp_c_api"]:
        raise AssertionError("top-level c_api_generate must match Model.generate detail")
    if "native in-process C API" not in payload["timing_notes"]:
        raise AssertionError("timing_notes must explain native C API generation")


def validate_read_only_temp_rerun(payload: dict[str, Any]) -> None:
    native_command = payload["c_api_generate"]["native_command"]
    if len(native_command) < 8:
        raise AssertionError("C API native command is too short to recover runner parameters")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    before = subprocess.check_output(
        ["git", "status", "--short", "--ignored", "--untracked-files=all"],
        cwd=ROOT,
        env=env,
        text=True,
    )
    with tempfile.TemporaryDirectory(prefix="flux-c-api-backend-comparison-") as temp_dir:
        temp_output = Path(temp_dir) / "comparison.json"
        subprocess.check_call(
            [
                sys.executable,
                str(ROOT / "flux" / "tests" / "run_llamacpp_c_api_backend_comparison.py"),
                "--output",
                str(temp_output),
                "--prompt",
                payload["prompt"],
                "--tokens",
                str(payload["max_tokens"]),
                "--ctx-size",
                native_command[5],
                "--threads",
                native_command[6],
            ],
            cwd=ROOT,
            env=env,
        )
        rerun_payload = load_json(temp_output)
        validate_payload(rerun_payload)
    after = subprocess.check_output(
        ["git", "status", "--short", "--ignored", "--untracked-files=all"],
        cwd=ROOT,
        env=env,
        text=True,
    )
    if before != after:
        raise AssertionError("temporary 11.2 runner replay changed the worktree status")


def main() -> int:
    if adpt_v1.LLAMACPP_C_API_BACKEND != "llama.cpp-c-api":
        raise AssertionError("C API backend constant mismatch")
    if "llama_cpp_c_api" not in adpt_v1.RUNTIME_GENERATE_RESPONSE_OPTIONAL_FIELDS:
        raise AssertionError("runtime generate validator must allow llama_cpp_c_api detail")
    payload = load_json(BENCHMARK)
    validate_payload(payload)
    validate_direct_c_api_attach_detach_path()
    validate_read_only_temp_rerun(payload)
    print("llama.cpp C API backend adapter validation ok")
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
        print(f"llama.cpp C API backend adapter validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
