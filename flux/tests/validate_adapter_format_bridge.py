#!/usr/bin/env python3
"""Validate ADPT-to-runtime bridge metadata and contract acceptance."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-format-bridge.md"
SCHEMA = ROOT / "docs" / "adpt-v1-metadata.schema.json"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
PROMPT = "Explain safe password hashing."


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "external_gguf_lora",
        "runtime_bridge",
        "GGUF LoRA",
        "does not embed",
        "ADPT metadata",
        "mock-adapter-runtime",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"adapter format bridge doc missing terms: {missing}")


def validate_schema() -> None:
    schema = load_json(SCHEMA)
    runtime_bridge = schema["properties"].get("runtime_bridge")
    if not runtime_bridge:
        raise AssertionError("metadata schema missing runtime_bridge property")
    if runtime_bridge.get("required") != list(adpt_v1.ADAPTER_RUNTIME_BRIDGE_FIELDS):
        raise AssertionError("runtime_bridge required fields do not match parser")
    kind = runtime_bridge["properties"]["kind"]
    if kind.get("enum") != ["external_gguf_lora"]:
        raise AssertionError("runtime_bridge.kind must lock to external_gguf_lora")


def validate_fixture_bridge() -> None:
    package = adpt_v1.parse_adpt(SECURITY)
    bridge = package.metadata.get("runtime_bridge")
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    if bridge["uri"] != "fixture://gguf-lora/security_stable_v1.gguf":
        raise AssertionError(f"unexpected bridge URI: {bridge}")

    with adpt_v1.Adapter.open(SECURITY) as adapter:
        if adapter.runtime_bridge != adpt_v1.normalize_adapter_runtime_bridge(bridge):
            raise AssertionError("Adapter.open did not expose normalized runtime bridge")
        model = adpt_v1.Model.open(
            "/models/qwen2.5-1.5b.gguf",
            base_model_id="qwen2.5-1.5b",
            backend="mock-adapter-runtime",
        )
        attached = model.attach_adapter(adapter)
        attached_bridge = attached["attached_adapters"][0].get("runtime_bridge")
        if attached_bridge != adapter.runtime_bridge:
            raise AssertionError("runtime attach response did not preserve bridge metadata")
        generated = model.generate(PROMPT, max_tokens=4)
        if generated["attached_adapters"][0].get("runtime_bridge") != adapter.runtime_bridge:
            raise AssertionError("runtime generate response did not preserve bridge metadata")


def validate_bridge_negatives() -> None:
    invalid = {
        "kind": "embedded_tensor_convert",
        "backend": "llama.cpp",
        "uri": "fixture://gguf-lora/security_stable_v1.gguf",
        "sha256": "1111111111111111111111111111111111111111111111111111111111111111",
        "payload": "gguf_lora",
    }
    try:
        adpt_v1.validate_adapter_runtime_bridge(invalid)
    except ValueError as exc:
        if "runtime_bridge.kind must be external_gguf_lora" not in str(exc):
            raise AssertionError(f"unexpected invalid bridge error: {exc}") from exc
    else:
        raise AssertionError("invalid bridge kind should fail")


def validate_cli_acceptance() -> None:
    prototype = ROOT / "flux" / "tests" / "llamacpp_lora_attach_prototype.py"
    output = subprocess.check_output(
        [
            sys.executable,
            str(prototype),
            str(SECURITY),
            "--prompt",
            PROMPT,
        ],
        cwd=ROOT,
        text=True,
    )
    record = json.loads(output)
    adpt_v1.validate_lora_attach_prototype_v1_record(record)
    if record["runtime_bridge"]["kind"] != "external_gguf_lora":
        raise AssertionError(f"unexpected prototype bridge: {record['runtime_bridge']}")


def main() -> int:
    validate_doc()
    validate_schema()
    validate_fixture_bridge()
    validate_bridge_negatives()
    validate_cli_acceptance()
    print("adapter format bridge validation ok")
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
        print(f"adapter format bridge validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
