#!/usr/bin/env python3
"""Validate the ADPT bridge for the real TinyLlama GGUF LoRA fixture pair."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any, Callable

import adpt_v1
import validate_real_llama_fixture_pair


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
REAL_ADPT = FIXTURE_ROOT / "candidate" / "law_tinyllama_real_lora_v1.adpt"
REAL_METADATA = FIXTURE_ROOT / "metadata" / "law_tinyllama_real_lora_v1.metadata.json"
SMOKE_BENCHMARK = ROOT / "benchmarks" / "real_llama_lora_attach_smoke.json"
PROMPT = "Say ok."


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return payload


def validate_bridge_matches_smoke() -> dict[str, Any]:
    validate_real_llama_fixture_pair.validate_files(
        validate_real_llama_fixture_pair.approved_fixture_root()
    )

    package = adpt_v1.parse_adpt(REAL_ADPT)
    metadata = load_json(REAL_METADATA)
    if package.metadata != metadata:
        raise AssertionError("checked-in metadata JSON does not match ADPT metadata")
    if package.metadata["adapter_id"] != "law_tinyllama_real_lora_v1":
        raise AssertionError(f"unexpected adapter id: {package.metadata['adapter_id']}")
    if package.metadata["base"] != "tinyllama-1.1b-chat-v1.0.Q2_K":
        raise AssertionError(f"unexpected base model id: {package.metadata['base']}")

    bridge = package.metadata.get("runtime_bridge")
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    normalized = adpt_v1.normalize_adapter_runtime_bridge(bridge)
    if "base_model" not in normalized:
        raise AssertionError("real artifact bridge must include base_model")
    if normalized["bytes"] != 9_023_744:
        raise AssertionError(f"unexpected LoRA byte count: {normalized['bytes']}")
    if normalized["base_model"]["bytes"] != 483_116_416:
        raise AssertionError(
            f"unexpected base byte count: {normalized['base_model']['bytes']}"
        )

    smoke = load_json(SMOKE_BENCHMARK)
    if normalized["uri"] != smoke["lora_adapter"]["path"]:
        raise AssertionError("runtime_bridge LoRA path does not match 8.4 smoke benchmark")
    if normalized["sha256"] != smoke["lora_adapter"]["sha256"]:
        raise AssertionError("runtime_bridge LoRA sha256 does not match 8.4 smoke benchmark")
    if normalized["base_model"]["uri"] != smoke["base_model"]["path"]:
        raise AssertionError("runtime_bridge base path does not match 8.4 smoke benchmark")
    if normalized["base_model"]["sha256"] != smoke["base_model"]["sha256"]:
        raise AssertionError("runtime_bridge base sha256 does not match 8.4 smoke benchmark")
    return normalized


def open_model(bridge: dict[str, Any]) -> adpt_v1.Model:
    base_model = bridge["base_model"]
    return adpt_v1.Model.open(
        base_model["uri"],
        base_model_id=base_model["model_id"],
        backend="mock-adapter-runtime",
    )


def validate_runtime_contract_accepts_real_bridge(bridge: dict[str, Any]) -> None:
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        if adapter.runtime_bridge != bridge:
            raise AssertionError("Adapter.open did not expose normalized real bridge metadata")
        model = open_model(bridge)
        attach = model.attach_adapter(adapter, scale=0.5)
        attached_bridge = attach["attached_adapters"][0]["runtime_bridge"]
        if attached_bridge != bridge:
            raise AssertionError("attach response did not preserve real runtime_bridge")
        generate = model.generate(PROMPT, max_tokens=4)
        generated_bridge = generate["attached_adapters"][0]["runtime_bridge"]
        if generated_bridge != bridge:
            raise AssertionError("generate response did not preserve real runtime_bridge")
        detach = model.detach_adapter(adapter.adapter_id)
        if detach["attached_adapters"]:
            raise AssertionError("detach response should clear attached adapters")


def expect_runtime_error(func: Callable[[], None], expected_code: str) -> None:
    try:
        func()
    except adpt_v1.RuntimeAPIError as exc:
        response = exc.to_json()
        if response["error"]["code"] != expected_code:
            raise AssertionError(
                f"expected {expected_code}, got {response['error']['code']}: {response}"
            ) from exc
    else:
        raise AssertionError(f"expected RuntimeAPIError {expected_code}")


def with_modified_bridge(bridge: dict[str, Any]) -> adpt_v1.Adapter:
    adapter = adpt_v1.Adapter.open(REAL_ADPT)
    adapter.runtime_bridge = copy.deepcopy(bridge)
    return adapter


def validate_runtime_contract_rejects_bad_references(bridge: dict[str, Any]) -> None:
    def bad_lora_hash() -> None:
        with with_modified_bridge(bridge) as adapter:
            adapter.runtime_bridge["sha256"] = "0" * 64
            open_model(bridge).attach_adapter(adapter)

    expect_runtime_error(bad_lora_hash, "artifact_hash_mismatch")

    def wrong_base_path() -> None:
        with with_modified_bridge(bridge) as adapter:
            model = adpt_v1.Model.open(
                ROOT / "flux" / "tests" / "fixtures" / "not-the-base.gguf",
                base_model_id=bridge["base_model"]["model_id"],
                backend="mock-adapter-runtime",
            )
            model.attach_adapter(adapter)

    expect_runtime_error(wrong_base_path, "base_model_path_mismatch")

    def wrong_open_model_id() -> None:
        with with_modified_bridge(bridge) as adapter:
            model = adpt_v1.Model.open(
                bridge["base_model"]["uri"],
                base_model_id="tinyllama-wrong-base",
                backend="mock-adapter-runtime",
            )
            model.attach_adapter(adapter)

    expect_runtime_error(wrong_open_model_id, "incompatible_adapter")

    def wrong_bridge_model_id() -> None:
        with with_modified_bridge(bridge) as adapter:
            adapter.runtime_bridge["base_model"]["model_id"] = "tinyllama-wrong-base"
            open_model(bridge).attach_adapter(adapter)

    expect_runtime_error(wrong_bridge_model_id, "base_model_mismatch")


def validate_direct_resolution(bridge: dict[str, Any]) -> None:
    with adpt_v1.Adapter.open(REAL_ADPT) as adapter:
        resolution = adpt_v1.resolve_and_verify_adapter_runtime_bridge(
            adapter,
            open_model(bridge),
            operation="Model.attach_adapter",
        )
    if not resolution or not resolution["resolved"]:
        raise AssertionError(f"real bridge did not resolve to local paths: {resolution}")
    if resolution["lora_path"] != bridge["uri"]:
        raise AssertionError("resolved LoRA path mismatch")
    if resolution["base_model_path"] != bridge["base_model"]["uri"]:
        raise AssertionError("resolved base model path mismatch")


def main() -> int:
    bridge = validate_bridge_matches_smoke()
    validate_direct_resolution(bridge)
    validate_runtime_contract_accepts_real_bridge(bridge)
    validate_runtime_contract_rejects_bad_references(bridge)
    print("ADPT real artifact bridge validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        json.JSONDecodeError,
        adpt_v1.ADPTParseError,
        adpt_v1.RuntimeAPIError,
    ) as exc:
        print(f"ADPT real artifact bridge validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
