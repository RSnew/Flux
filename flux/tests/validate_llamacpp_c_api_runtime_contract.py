#!/usr/bin/env python3
"""Validate the Phase 10 in-process llama.cpp C API runtime contract."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "llamacpp-c-api-runtime-contract.md"
ABI_HEADER = ROOT / "flux" / "runtime" / "adapter_runtime_c_api.h"
REAL_ADPT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "adapters"
    / "candidate"
    / "law_tinyllama_real_lora_v1.adpt"
)

REQUIRED_LLAMA_SYMBOLS = (
    "llama_backend_init",
    "llama_backend_free",
    "llama_model_default_params",
    "llama_model_load_from_file",
    "llama_context_default_params",
    "llama_init_from_model",
    "llama_free",
    "llama_model_free",
    "llama_adapter_lora_init",
    "llama_set_adapters_lora",
    "llama_adapter_lora_free",
    "llama_model_get_vocab",
    "llama_tokenize",
    "llama_batch_get_one",
    "llama_decode",
    "llama_sampler_chain_default_params",
    "llama_sampler_chain_init",
    "llama_sampler_chain_add",
    "llama_sampler_init_greedy",
    "llama_sampler_sample",
    "llama_sampler_accept",
    "llama_token_to_piece",
    "llama_sampler_free",
)

REQUIRED_DOC_TEXT = (
    "Task id: 10.1 C API Runtime Shim Contract.",
    'backend="llama.cpp-c-api"',
    "Model.open(base_path",
    "Adapter.open(path)",
    "Model.attach_adapter(adapter, scale)",
    "Model.generate(prompt, max_tokens)",
    "Model.detach_adapter(adapter_id)",
    "Adapter.close()",
    "model handle",
    "adapter handle",
    "llama_model_params.use_mmap = true",
    "llama_model_params.use_mlock = false",
    'runtime_bridge.kind == "external_gguf_lora"',
    'runtime_bridge.backend == "llama.cpp"',
    'runtime_bridge.payload == "gguf_lora"',
    "runtime_bridge.base_model",
    "SHA-256",
    "llama_set_adapters_lora(ctx, NULL, 0, NULL)",
    "attached_adapters: []",
    "benchmark JSON v1",
    "read-only",
    "system temporary directory",
    "must not download model artifacts",
)

REQUIRED_ERROR_CODES = (
    "backend_unavailable",
    "invalid_request",
    "adapter_closed",
    "adapter_not_attached",
    "incompatible_adapter",
    "adapter_limit_exceeded",
    "backend_init_failed",
    "model_open_failed",
    "context_create_failed",
    "adapter_bridge_invalid",
    "adapter_load_failed",
    "adapter_attach_failed",
    "generate_failed",
    "native_decode_failed",
    "native_sampling_failed",
    "native_cleanup_failed",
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


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def validate_llama_header_symbols() -> None:
    prefix = check_output(["pkg-config", "--variable=prefix", "llama"])
    header = Path(prefix) / "include" / "llama.h"
    text = header.read_text(encoding="utf-8")
    missing = [symbol for symbol in REQUIRED_LLAMA_SYMBOLS if symbol not in text]
    if missing:
        raise AssertionError(f"installed llama.h missing required C API symbols: {missing}")


def validate_doc_text() -> None:
    text = DOC.read_text(encoding="utf-8")
    missing = [item for item in REQUIRED_DOC_TEXT if item not in text]
    if missing:
        raise AssertionError(f"C API runtime contract missing required text: {missing}")

    missing_symbols = [symbol for symbol in REQUIRED_LLAMA_SYMBOLS if symbol not in text]
    if missing_symbols:
        raise AssertionError(f"C API runtime contract missing llama symbols: {missing_symbols}")

    missing_codes = [code for code in REQUIRED_ERROR_CODES if code not in text]
    if missing_codes:
        raise AssertionError(f"C API runtime contract missing error codes: {missing_codes}")

    missing_fields = [field for field in REQUIRED_BENCHMARK_FIELDS if field not in text]
    if missing_fields:
        raise AssertionError(f"C API runtime contract missing benchmark fields: {missing_fields}")

    cleanup_start = text.find("## Cleanup Order")
    if cleanup_start < 0:
        raise AssertionError("C API runtime contract missing Cleanup Order section")
    cleanup_text = text[cleanup_start:]
    cleanup_order = (
        "llama_sampler_free",
        "llama_set_adapters_lora(ctx, NULL, 0, NULL)",
        "llama_adapter_lora_free",
        "llama_free",
        "llama_model_free",
        "Adapter.close()",
        "llama_backend_free",
    )
    positions = [cleanup_text.find(item) for item in cleanup_order]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise AssertionError("C API cleanup order is missing or out of order")


def validate_abi_compatibility() -> None:
    text = ABI_HEADER.read_text(encoding="utf-8")
    required = (
        "flux_ar_model_handle",
        "flux_ar_adapter_handle",
        "flux_ar_model_open",
        "flux_ar_model_attach_adapter",
        "flux_ar_model_detach_adapter",
        "flux_ar_model_generate",
        "flux_ar_adapter_close",
        "flux_ar_response_json_free",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"existing Flux C ABI no longer exposes required envelope: {missing}")


def validate_real_bridge_anchor() -> None:
    package = adpt_v1.parse_adpt(REAL_ADPT)
    bridge = package.metadata.get("runtime_bridge")
    adpt_v1.validate_adapter_runtime_bridge(bridge)
    normalized = adpt_v1.normalize_adapter_runtime_bridge(bridge)

    doc = DOC.read_text(encoding="utf-8")
    required_values = (
        normalized["kind"],
        normalized["backend"],
        normalized["payload"],
        normalized["base_model"]["model_id"],
    )
    missing = [value for value in required_values if value not in doc]
    if missing:
        raise AssertionError(f"C API contract missing real bridge anchors: {missing}")


def main() -> int:
    validate_llama_header_symbols()
    validate_doc_text()
    validate_abi_compatibility()
    validate_real_bridge_anchor()
    print("llama.cpp C API runtime contract validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
        adpt_v1.ADPTParseError,
    ) as exc:
        print(f"llama.cpp C API runtime contract validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
