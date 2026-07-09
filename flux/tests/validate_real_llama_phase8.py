#!/usr/bin/env python3
"""Validate Phase 8 real llama.cpp artifact-unblock documents and checks."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
INVENTORY_SCRIPT = ROOT / "flux" / "tests" / "llama_real_artifact_inventory.py"
INVENTORY_DOC = ROOT / "docs" / "real-llama-artifact-inventory.md"
ACQUISITION_DOC = ROOT / "docs" / "real-llama-fixture-acquisition.md"
TOOLCHAIN_DOC = ROOT / "docs" / "llama-toolchain-status.md"
TWO_GIB = 2 * 1024 * 1024 * 1024


def read_doc(path: Path) -> str:
    if not path.exists():
        raise AssertionError(f"missing required document: {path}")
    return path.read_text(encoding="utf-8")


def run_inventory_json() -> dict[str, Any]:
    output = subprocess.check_output(
        [sys.executable, str(INVENTORY_SCRIPT), "--format", "json"],
        cwd=ROOT,
        text=True,
    )
    payload = json.loads(output)
    if not isinstance(payload, dict):
        raise AssertionError("inventory JSON payload must be an object")
    return payload


def validate_inventory() -> None:
    doc = read_doc(INVENTORY_DOC)
    required_terms = (
        "Task id: 8.1 Local Real Artifact Inventory.",
        "python3 flux/tests/llama_real_artifact_inventory.py --output docs/real-llama-artifact-inventory.md",
        "false_positive_build_cache_matches: 0",
        "Compatible local base GGUF + GGUF LoRA pair: not found",
    )
    missing = [term for term in required_terms if term not in doc]
    if missing:
        raise AssertionError(f"inventory doc missing terms: {missing}")

    payload = run_inventory_json()
    summary = payload.get("summary", {})
    if summary.get("false_positive_build_cache_matches") != 0:
        raise AssertionError(f"inventory reported build/cache false positives: {summary}")
    artifacts = payload.get("artifacts", [])
    if not isinstance(artifacts, list):
        raise AssertionError("inventory artifacts must be a list")
    pruned = set(summary.get("pruned_directory_names", []))
    seen_paths: set[str] = set()
    for item in artifacts:
        path = Path(item["path"])
        key = str(path)
        if key in seen_paths:
            raise AssertionError(f"inventory emitted duplicate artifact path: {path}")
        seen_paths.add(key)
        if any(part in pruned for part in path.parts):
            raise AssertionError(f"inventory leaked pruned build/cache path: {path}")
        lowered = str(path).lower()
        if "/build/" in lowered or "cache" in lowered:
            raise AssertionError(f"inventory leaked build/cache-like path: {path}")


def validate_acquisition_plan() -> None:
    doc = read_doc(ACQUISITION_DOC)
    required_terms = (
        "Task id: 8.2 Tiny Fixture Acquisition Plan.",
        "No download was performed in this round.",
        "/Volumes/RSnew_HardDisk/2T训练ai计划/model-fixtures",
        "/Volumes/Mac/2T训练ai计划/model-fixtures",
        "TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF",
        "tinyllama-1.1b-chat-v1.0.Q2_K.gguf",
        "030a469a63576d59f601ef5608846b7718eaa884dd820e9aa7493efec1788afa",
        "juanvic/Bob-tinyllma-law-lora-F16-GGUF",
        "Bob-tinyllma-law-lora-f16.gguf",
        "687a8a95e3fb9c48cf385db411d1e70d600a428f8410adc46158cab439f286cc",
        "Total planned download bytes: 492140160",
        "under 2 GiB",
    )
    missing = [term for term in required_terms if term not in doc]
    if missing:
        raise AssertionError(f"acquisition doc missing terms: {missing}")
    if "Total planned download bytes: 492140160" in doc and 492_140_160 >= TWO_GIB:
        raise AssertionError("fixture acquisition plan exceeds the 2 GiB round budget")


def validate_toolchain_status() -> None:
    doc = read_doc(TOOLCHAIN_DOC)
    required_terms = (
        "Task id: 8.3 llama.cpp Toolchain Check.",
        "`llama-cli`",
        "`--lora`",
        "`--mmap`",
        "LLAMA_CACHE=/Volumes/Mac/2T训练ai计划/model-fixtures/llama-cache",
    )
    missing = [term for term in required_terms if term not in doc]
    if missing:
        raise AssertionError(f"toolchain doc missing terms: {missing}")

    llama_cli = shutil.which("llama-cli")
    if llama_cli:
        help_text = subprocess.check_output(["llama-cli", "--help"], cwd=ROOT, text=True, stderr=subprocess.STDOUT)
        if "--lora" not in help_text:
            raise AssertionError("llama-cli --help does not expose --lora")
        if "--mmap" not in help_text:
            raise AssertionError("llama-cli --help does not expose --mmap")
    elif "blocked_reason: llama-cli not found on PATH" not in doc:
        raise AssertionError("llama-cli missing but toolchain doc has no blocked reason")


def main() -> int:
    validate_inventory()
    validate_acquisition_plan()
    validate_toolchain_status()
    print("real llama phase8 validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        print(f"real llama phase8 validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
