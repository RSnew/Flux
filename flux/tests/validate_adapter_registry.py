#!/usr/bin/env python3
"""Validate AdapterRegistry directory scanning and metadata indexes."""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"


def ids(entries: tuple[adpt_v1.AdapterRegistryEntry, ...]) -> list[str]:
    return [entry.adapter_id for entry in entries]


def validate_scan_and_get() -> None:
    registry = adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT)
    if ids(registry.entries) != [
        "security_stable_v1",
        "code_candidate_v1",
        "law_tinyllama_real_lora_v1",
        "flux_archive_v1",
    ]:
        raise AssertionError(f"unexpected registry order: {ids(registry.entries)}")

    security = registry.get("security_stable_v1")
    if security.domain != "security" or security.status != "stable":
        raise AssertionError(f"unexpected security entry: {security}")
    if security.base_model_id != "qwen2.5-1.5b":
        raise AssertionError(f"unexpected base_model_id: {security}")
    if security.rank != 8 or security.dtype != "f16":
        raise AssertionError(f"unexpected rank/dtype: {security}")
    if security.package.path != security.path:
        raise AssertionError("registry entry should keep parsed package")

    law = registry.get("law_tinyllama_real_lora_v1")
    if law.domain != "law" or law.status != "candidate":
        raise AssertionError(f"unexpected law entry: {law}")
    if law.base_model_id != "tinyllama-1.1b-chat-v1.0.Q2_K":
        raise AssertionError(f"unexpected law base_model_id: {law}")
    bridge = law.package.metadata.get("runtime_bridge")
    if not bridge or "base_model" not in bridge:
        raise AssertionError("law real-reference fixture should include runtime_bridge.base_model")


def validate_queries() -> None:
    registry = adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT)
    cases = (
        ({"domain": "security"}, ["security_stable_v1"]),
        ({"domain": "law"}, ["law_tinyllama_real_lora_v1"]),
        ({"status": "candidate"}, ["code_candidate_v1", "law_tinyllama_real_lora_v1"]),
        ({"status": "archive"}, ["flux_archive_v1"]),
        (
            {"base_model_id": "qwen2.5-1.5b"},
            ["security_stable_v1", "code_candidate_v1", "flux_archive_v1"],
        ),
        (
            {"base_model_id": "tinyllama-1.1b-chat-v1.0.Q2_K"},
            ["law_tinyllama_real_lora_v1"],
        ),
        (
            {"version": "v1"},
            [
                "security_stable_v1",
                "code_candidate_v1",
                "law_tinyllama_real_lora_v1",
                "flux_archive_v1",
            ],
        ),
        (
            {
                "domain": "code",
                "status": "candidate",
                "base_model_id": "qwen2.5-1.5b",
                "version": "v1",
            },
            ["code_candidate_v1"],
        ),
        ({"domain": "training"}, []),
    )

    for filters, expected_ids in cases:
        actual_ids = ids(registry.query(**filters))
        if actual_ids != expected_ids:
            raise AssertionError(f"query {filters} expected {expected_ids}, got {actual_ids}")


def validate_registry_errors() -> None:
    try:
        adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT / "missing")
    except adpt_v1.ADPTParseError as exc:
        if "registry root not found" not in str(exc):
            raise AssertionError(f"unexpected missing root error: {exc}") from exc
    else:
        raise AssertionError("missing registry root should fail")

    try:
        adpt_v1.AdapterRegistry.scan(FIXTURE_ROOT / "stable" / "security_stable_v1.adpt")
    except adpt_v1.ADPTParseError as exc:
        if "root is not a directory" not in str(exc):
            raise AssertionError(f"unexpected non-directory root error: {exc}") from exc
    else:
        raise AssertionError("file registry root should fail")

    with tempfile.TemporaryDirectory(prefix="adpt-registry-") as temp_dir:
        temp_root = Path(temp_dir)
        shutil.copytree(FIXTURE_ROOT / "stable", temp_root / "stable")
        (temp_root / "candidate").mkdir()
        shutil.copy2(
            FIXTURE_ROOT / "stable" / "security_stable_v1.adpt",
            temp_root / "candidate" / "security_stable_v1.adpt",
        )
        try:
            adpt_v1.AdapterRegistry.scan(temp_root)
        except adpt_v1.ADPTParseError as exc:
            if "status does not match registry directory" not in str(exc):
                raise AssertionError(f"unexpected status mismatch error: {exc}") from exc
        else:
            raise AssertionError("status/directory mismatch should fail")


def main() -> int:
    validate_scan_and_get()
    validate_queries()
    validate_registry_errors()
    print("adapter registry directory layout validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, adpt_v1.ADPTParseError) as exc:
        print(f"adapter registry validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
