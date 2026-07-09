#!/usr/bin/env python3
"""Validate mock llama.cpp LoRA attach/generate/detach prototype output."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "adapter-runtime-api-contract.md"
PROTOTYPE = ROOT / "flux" / "tests" / "llamacpp_lora_attach_prototype.py"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
PROMPT = "Explain safe password hashing."


def validate_doc_terms() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "llama.cpp LoRA attach prototype",
        "mock_llama_cpp_lora",
        "external_gguf_lora",
        "attach/generate/detach",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"runtime contract doc missing LoRA prototype terms: {missing}")


def assert_prototype_record(record: dict[str, Any]) -> None:
    adpt_v1.validate_lora_attach_prototype_v1_record(record)
    if record["backend"] != "mock-adapter-runtime":
        raise AssertionError(f"unexpected backend: {record}")
    if record["backend_marker"] != "mock_llama_cpp_lora":
        raise AssertionError(f"missing mock LoRA marker: {record}")
    if record["runtime_bridge"]["kind"] != "external_gguf_lora":
        raise AssertionError(f"unexpected runtime bridge: {record['runtime_bridge']}")

    lifecycle = record["lifecycle"]
    attached = lifecycle["attach"]["attached_adapters"]
    generated = lifecycle["generate"]["attached_adapters"]
    if attached[0]["adapter_id"] != "security_stable_v1":
        raise AssertionError(f"unexpected attached adapter: {attached}")
    if generated[0]["runtime_bridge"] != record["runtime_bridge"]:
        raise AssertionError("generate lifecycle did not preserve runtime bridge")
    if lifecycle["detach"]["attached_adapters"]:
        raise AssertionError("detach lifecycle should clear attached adapters")

    benchmark = record["benchmark"]
    if benchmark["backend"] != record["backend"]:
        raise AssertionError("benchmark backend must match lifecycle backend")
    if benchmark["adapter"] != record["adapter_id"]:
        raise AssertionError("benchmark adapter must match lifecycle adapter")
    for timing in ("load_ms", "mmap_ms", "attach_ms", "generate_ms", "detach_ms"):
        if benchmark[timing] < 0:
            raise AssertionError(f"negative benchmark timing {timing}: {benchmark}")


def validate_direct_api() -> None:
    record = adpt_v1.run_llamacpp_lora_attach_prototype(
        SECURITY,
        prompt=PROMPT,
        backend="mock-adapter-runtime",
    )
    assert_prototype_record(record)


def validate_cli() -> None:
    output = subprocess.check_output(
        [
            sys.executable,
            str(PROTOTYPE),
            str(SECURITY),
            "--prompt",
            PROMPT,
        ],
        cwd=ROOT,
        text=True,
    )
    assert_prototype_record(json.loads(output))


def validate_real_backend_unavailable() -> None:
    try:
        adpt_v1.run_llamacpp_lora_attach_prototype(
            SECURITY,
            prompt=PROMPT,
            backend="llama.cpp",
        )
    except adpt_v1.RuntimeAPIError as exc:
        response = exc.to_json()
        if response["error"]["code"] != "backend_unavailable":
            raise AssertionError(f"unexpected llama.cpp unavailable error: {response}")
        if response["backend"] != "llama.cpp":
            raise AssertionError(f"unavailable error should identify llama.cpp: {response}")
    else:
        raise AssertionError("llama.cpp backend should remain unavailable in v0 prototype")


def main() -> int:
    validate_doc_terms()
    validate_direct_api()
    validate_cli()
    validate_real_backend_unavailable()
    print("llama.cpp LoRA attach prototype validation ok")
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
        print(f"llama.cpp LoRA attach prototype validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
