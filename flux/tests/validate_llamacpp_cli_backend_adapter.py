#!/usr/bin/env python3
"""Validate the llama.cpp-cli backend adapter command construction path."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)
PROMPT = "Say ok."


def command_value(command: list[str], flag: str) -> str:
    try:
        index = command.index(flag)
    except ValueError as exc:
        raise AssertionError(f"command missing flag {flag}: {command}") from exc
    try:
        return command[index + 1]
    except IndexError as exc:
        raise AssertionError(f"command flag {flag} missing value: {command}") from exc


def validate_command_shape(request: dict[str, Any], bridge: dict[str, Any]) -> None:
    command = request["command"]
    if not isinstance(command, list) or not command:
        raise AssertionError(f"command must be a non-empty list: {request}")

    llama_cli = shutil.which("llama-cli")
    if llama_cli is None:
        raise AssertionError("llama-cli not found on PATH")
    if command[0] != llama_cli:
        raise AssertionError(f"command should use PATH llama-cli: {command}")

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
        raise AssertionError(f"llama-cli command missing flags: {missing}: {command}")
    if "--lora-scaled" in command:
        raise AssertionError(f"scale=1.0 command should use --lora, not --lora-scaled: {command}")
    if command_value(command, "-m") != bridge["base_model"]["uri"]:
        raise AssertionError(f"base GGUF path mismatch: {command}")
    if command_value(command, "--lora") != bridge["uri"]:
        raise AssertionError(f"LoRA GGUF path mismatch: {command}")
    if command_value(command, "-p") != PROMPT:
        raise AssertionError(f"prompt mismatch: {command}")
    if command_value(command, "-n") != "4":
        raise AssertionError(f"token count mismatch: {command}")
    if command_value(command, "-t") != "2":
        raise AssertionError(f"thread count mismatch: {command}")
    if command_value(command, "-c") != "96":
        raise AssertionError(f"context size mismatch: {command}")


def validate_backend_adapter() -> None:
    fixture_root = validate_real_llama_fixture_pair.approved_fixture_root()
    validate_real_llama_fixture_pair.validate_files(fixture_root)

    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        bridge = adapter.runtime_bridge
        if bridge is None:
            raise AssertionError("real ADPT fixture must expose runtime_bridge")
        base_model = bridge["base_model"]
        model = adpt_v1.Model.open(
            base_model["uri"],
            base_model_id=base_model["model_id"],
            backend=adpt_v1.LLAMACPP_CLI_BACKEND,
        )
        attach = model.attach_adapter(adapter, scale=1.0)
        adpt_v1.validate_runtime_success_response(attach)

        request = model.build_llamacpp_cli_command(
            PROMPT,
            max_tokens=4,
            threads=2,
            ctx_size=96,
        )
        validate_command_shape(request, bridge)
        if request["launches_process"] is not False:
            raise AssertionError("9.2 command construction validator must not launch llama-cli")
        if request["base_model_path"] != bridge["base_model"]["uri"]:
            raise AssertionError(f"request base path mismatch: {request}")
        if request["lora_path"] != bridge["uri"]:
            raise AssertionError(f"request LoRA path mismatch: {request}")
        if request["adapter_id"] != adapter.adapter_id:
            raise AssertionError(f"request adapter id mismatch: {request}")
        if request["prompt_hash"] != adpt_v1.prompt_sha256(PROMPT):
            raise AssertionError(f"request prompt hash mismatch: {request}")

        for label, path in (
            ("runtime_bridge base model", request["base_model_path"]),
            ("runtime_bridge LoRA", request["lora_path"]),
        ):
            adpt_v1.validate_approved_model_fixture_path(
                path,
                label=label,
                operation="Model.generate",
                backend=model.backend,
            )

        if str(REAL_ADPT) in request["command"]:
            raise AssertionError("llama-cli command must reference GGUF paths, not the ADPT path")
        lora_bytes = bridge["bytes"]
        base_bytes = bridge["base_model"]["bytes"]
        if REAL_ADPT.stat().st_size >= min(lora_bytes, base_bytes):
            raise AssertionError("ADPT package should not embed external GGUF payload bytes")

        detach = model.detach_adapter(adapter.adapter_id)
        adpt_v1.validate_runtime_success_response(detach)
        if detach["attached_adapters"]:
            raise AssertionError(f"detach should clear llama.cpp-cli adapter state: {detach}")


def main() -> int:
    validate_backend_adapter()
    print("llama.cpp-cli backend adapter validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"llama.cpp-cli backend adapter validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
