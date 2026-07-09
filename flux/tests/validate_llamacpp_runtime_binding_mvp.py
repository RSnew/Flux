#!/usr/bin/env python3
"""Validate the Phase 9 llama.cpp runtime binding MVP boundary document."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "llamacpp-runtime-binding-mvp.md"
REAL_ADPT = ROOT / "flux" / "tests" / "fixtures" / "adapters" / "candidate" / "law_tinyllama_real_lora_v1.adpt"
SMOKE_BENCHMARK = ROOT / "benchmarks" / "real_llama_lora_attach_smoke.json"


REQUIRED_TEXT = (
    "Task id: 9.1 Runtime Binding Boundary.",
    "Model.open",
    "Model.attach_adapter",
    "Model.generate",
    "Model.detach_adapter",
    "llama.cpp-cli",
    "future in-process llama.cpp C API",
    "runtime_bridge",
    "external_gguf_lora",
    "runtime_bridge.base_model",
    "SHA-256",
    "does not embed GGUF",
    "before launching",
    "--mmap",
    "--lora",
    "--single-turn",
    "--offline",
    "attached_adapters: []",
    "Adapter.close()",
    "cache",
)

REQUIRED_BENCHMARK_FIELDS = (
    "load_ms",
    "mmap_ms",
    "attach_ms",
    "first_token_ms",
    "generate_ms",
    "detach_ms",
    "cache_hit",
    "cache_items",
    "mapped_mib",
    "rss_mib",
    "backend",
    "base_model_id",
    "prompt_hash",
    "ok",
)


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return payload


def validate_doc_text(text: str) -> None:
    missing = [item for item in REQUIRED_TEXT if item not in text]
    if missing:
        raise AssertionError(f"runtime binding MVP doc missing required text: {missing}")
    missing_fields = [field for field in REQUIRED_BENCHMARK_FIELDS if field not in text]
    if missing_fields:
        raise AssertionError(f"runtime binding MVP doc missing benchmark fields: {missing_fields}")


def validate_doc_matches_real_bridge(text: str) -> None:
    package = adpt_v1.parse_adpt(REAL_ADPT)
    bridge = package.metadata.get("runtime_bridge")
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    normalized = adpt_v1.normalize_adapter_runtime_bridge(bridge)
    smoke = load_json(SMOKE_BENCHMARK)

    required_values = (
        package.metadata["adapter_id"],
        normalized["kind"],
        normalized["backend"],
        normalized["payload"],
        normalized["base_model"]["model_id"],
        "benchmarks/real_llama_lora_attach_smoke.json",
    )
    missing_values = [value for value in required_values if value not in text]
    if missing_values:
        raise AssertionError(f"runtime binding MVP doc missing real bridge anchors: {missing_values}")

    if normalized["uri"] != smoke["lora_adapter"]["path"]:
        raise AssertionError("real ADPT LoRA path no longer matches Phase 8 smoke benchmark")
    if normalized["sha256"] != smoke["lora_adapter"]["sha256"]:
        raise AssertionError("real ADPT LoRA sha256 no longer matches Phase 8 smoke benchmark")
    if normalized["base_model"]["uri"] != smoke["base_model"]["path"]:
        raise AssertionError("real ADPT base path no longer matches Phase 8 smoke benchmark")
    if normalized["base_model"]["sha256"] != smoke["base_model"]["sha256"]:
        raise AssertionError("real ADPT base sha256 no longer matches Phase 8 smoke benchmark")


def main() -> int:
    text = DOC.read_text(encoding="utf-8")
    validate_doc_text(text)
    validate_doc_matches_real_bridge(text)
    print("llama.cpp runtime binding MVP boundary validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError, adpt_v1.ADPTParseError) as exc:
        print(f"llama.cpp runtime binding MVP boundary validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
