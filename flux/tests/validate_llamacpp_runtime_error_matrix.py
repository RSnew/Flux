#!/usr/bin/env python3
"""Validate deterministic Phase 9 runtime errors before llama-cli launch."""

from __future__ import annotations

import copy
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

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


def real_bridge() -> dict[str, Any]:
    validate_real_llama_fixture_pair.validate_files(
        validate_real_llama_fixture_pair.approved_fixture_root()
    )
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        if adapter.runtime_bridge is None:
            raise AssertionError("real ADPT fixture must expose runtime_bridge")
        return copy.deepcopy(adapter.runtime_bridge)


def modified_adapter(bridge: dict[str, Any]) -> adpt_v1.Adapter:
    adapter = adpt_v1.Adapter.open(REAL_ADPT)
    adapter.runtime_bridge = copy.deepcopy(bridge)
    return adapter


def open_cli_model(bridge: dict[str, Any], *, base_model_id: str | None = None, base_path: str | Path | None = None) -> adpt_v1.Model:
    base_model = bridge["base_model"]
    return adpt_v1.Model.open(
        base_model["uri"] if base_path is None else base_path,
        base_model_id=base_model["model_id"] if base_model_id is None else base_model_id,
        backend=adpt_v1.LLAMACPP_CLI_BACKEND,
    )


def expect_runtime_error(
    name: str,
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
        raise AssertionError(f"{name}: expected RuntimeAPIError {expected_code}")

    adpt_v1.validate_runtime_error_response(response)
    if response["error"]["code"] != expected_code:
        raise AssertionError(f"{name}: expected {expected_code}, got {response}")
    if response["operation"] != expected_operation:
        raise AssertionError(f"{name}: expected failure during {expected_operation}, got {response}")
    if response["backend"] != adpt_v1.LLAMACPP_CLI_BACKEND:
        raise AssertionError(f"{name}: error should identify llama.cpp-cli backend: {response}")
    if "command" in response["error"]["details"]:
        raise AssertionError(f"{name}: pre-launch error must not include a llama-cli command: {response}")
    return response


def validate_error_matrix() -> None:
    bridge = real_bridge()
    responses: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="flux-llamacpp-error-matrix-") as temp_dir:
        missing_lora = Path(temp_dir) / "missing-lora.gguf"
        wrong_base_path = Path(temp_dir) / "wrong-base.gguf"

        def missing_lora_file() -> None:
            mutated = copy.deepcopy(bridge)
            mutated["uri"] = str(missing_lora)
            with modified_adapter(mutated) as adapter:
                open_cli_model(bridge).attach_adapter(adapter)

        responses["missing_lora_file"] = expect_runtime_error(
            "missing_lora_file",
            missing_lora_file,
            expected_code="artifact_not_found",
        )

        def wrong_lora_hash() -> None:
            mutated = copy.deepcopy(bridge)
            mutated["sha256"] = "0" * 64
            with modified_adapter(mutated) as adapter:
                open_cli_model(bridge).attach_adapter(adapter)

        responses["wrong_lora_hash"] = expect_runtime_error(
            "wrong_lora_hash",
            wrong_lora_hash,
            expected_code="artifact_hash_mismatch",
        )

        def wrong_base_path_case() -> None:
            with modified_adapter(bridge) as adapter:
                open_cli_model(bridge, base_path=wrong_base_path).attach_adapter(adapter)

        responses["wrong_base_path"] = expect_runtime_error(
            "wrong_base_path",
            wrong_base_path_case,
            expected_code="base_model_path_mismatch",
        )

        def wrong_base_hash() -> None:
            mutated = copy.deepcopy(bridge)
            mutated["base_model"]["sha256"] = "0" * 64
            with modified_adapter(mutated) as adapter:
                open_cli_model(bridge).attach_adapter(adapter)

        responses["wrong_base_hash"] = expect_runtime_error(
            "wrong_base_hash",
            wrong_base_hash,
            expected_code="artifact_hash_mismatch",
        )

        def incompatible_base_model_id() -> None:
            with modified_adapter(bridge) as adapter:
                open_cli_model(bridge, base_model_id="tinyllama-wrong-base").attach_adapter(adapter)

        responses["incompatible_base_model_id"] = expect_runtime_error(
            "incompatible_base_model_id",
            incompatible_base_model_id,
            expected_code="incompatible_adapter",
        )

        def unsupported_bridge_kind() -> None:
            mutated = copy.deepcopy(bridge)
            mutated["kind"] = "embedded_gguf_lora"
            with modified_adapter(mutated) as adapter:
                open_cli_model(bridge).attach_adapter(adapter)

        responses["unsupported_bridge_kind"] = expect_runtime_error(
            "unsupported_bridge_kind",
            unsupported_bridge_kind,
            expected_code="unsupported_bridge_kind",
        )

    if set(responses) != {
        "missing_lora_file",
        "wrong_lora_hash",
        "wrong_base_path",
        "wrong_base_hash",
        "incompatible_base_model_id",
        "unsupported_bridge_kind",
    }:
        raise AssertionError(f"runtime error matrix did not cover all cases: {responses}")


def main() -> int:
    validate_error_matrix()
    print("llama.cpp runtime error matrix validation ok")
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
        print(f"llama.cpp runtime error matrix validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
