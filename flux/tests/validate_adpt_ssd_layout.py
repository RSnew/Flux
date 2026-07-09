#!/usr/bin/env python3
"""Validate ADPT SSD layout profiling and repack planning."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import make_adpt_fixtures


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
EXPECTED_SECURITY = FIXTURE_ROOT / "expected_security_ssd_layout.json"
CLI = ROOT / "flux" / "tests" / "adapter_ssd_layout.py"
DOC = ROOT / "docs" / "adpt-ssd-layout.md"


def assert_security_report(report: dict[str, Any]) -> None:
    adpt_v1.validate_ssd_layout_report_v1(report)
    if report["adapter"] != "security_stable_v1":
        raise AssertionError(f"unexpected adapter: {report['adapter']}")
    if report["current"]["random_reads"] != 1:
        raise AssertionError(f"security fixture should already be sequential: {report}")
    if report["proposed"]["random_reads"] != 1:
        raise AssertionError(f"security proposed layout should stay sequential: {report}")
    if report["improvement"]["needs_repack"] is not False:
        raise AssertionError(f"security fixture should not need repack: {report}")
    if report["improvement"]["random_reads_delta"] != 0:
        raise AssertionError(f"security fixture should have no random-read delta: {report}")
    if report["current"]["storage_order"] != report["current"]["access_order"]:
        raise AssertionError(f"security fixture storage/access order drifted: {report}")


def validate_direct_security_report() -> None:
    report = adpt_v1.inspect_adpt_ssd_layout(SECURITY)
    assert_security_report(report)
    expected = json.loads(EXPECTED_SECURITY.read_text(encoding="utf-8"))
    if report != expected:
        raise AssertionError("security SSD layout report differs from golden JSON")


def fragmented_security_spec() -> make_adpt_fixtures.FixtureSpec:
    metadata = make_adpt_fixtures.metadata(
        name="Fragmented Security v1",
        adapter_id="fragmented_security_v1",
        domain="security",
        base="qwen2.5-1.5b",
        status="stable",
        version="v1",
        valid_from="2026-07-08",
        rank=8,
        dtype="f16",
        confidence=0.50,
        dataset_name="fragmented-security-smoke",
        dataset_rows=2,
        eval_name="fragmented-security-golden",
        eval_score=0.90,
        eval_threshold=0.80,
    )
    return make_adpt_fixtures.FixtureSpec(
        status_dir="stable",
        filename="fragmented_security_v1.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec(
                "lora.security.layers.0.attention.wq.b",
                (4, 8),
                "lora_b",
            ),
            make_adpt_fixtures.TensorSpec(
                "lora.security.layers.0.attention.wq.a",
                (8, 4),
                "lora_a",
            ),
        ),
    )


def validate_fragmented_repack_plan() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        adapter_path = Path(tmp) / "fragmented_security_v1.adpt"
        adapter_path.write_bytes(make_adpt_fixtures.build_adpt_bytes(fragmented_security_spec()))
        report = adpt_v1.inspect_adpt_ssd_layout(adapter_path)
    adpt_v1.validate_ssd_layout_report_v1(report)

    if report["current"]["storage_order"] != [
        "lora.security.layers.0.attention.wq.b",
        "lora.security.layers.0.attention.wq.a",
    ]:
        raise AssertionError(f"fragmented storage order mismatch: {report}")
    if report["current"]["access_order"] != [
        "lora.security.layers.0.attention.wq.a",
        "lora.security.layers.0.attention.wq.b",
    ]:
        raise AssertionError(f"fragmented access order mismatch: {report}")
    if report["current"]["random_reads"] != 2 or report["proposed"]["random_reads"] != 1:
        raise AssertionError(f"fragmented report should reduce random reads: {report}")
    if report["improvement"]["needs_repack"] is not True:
        raise AssertionError(f"fragmented report should request repack: {report}")
    if report["improvement"]["random_reads_delta"] != 1:
        raise AssertionError(f"fragmented random-read delta mismatch: {report}")
    if report["improvement"]["estimated_cold_load_ms_delta"] <= 0:
        raise AssertionError(f"fragmented cold-load estimate should improve: {report}")


def validate_cli() -> None:
    output = subprocess.check_output(
        [sys.executable, str(CLI), str(SECURITY)],
        text=True,
    )
    assert_security_report(json.loads(output))

    multi_output = subprocess.check_output(
        [sys.executable, str(CLI), str(SECURITY), str(SECURITY)],
        text=True,
    )
    parsed = json.loads(multi_output)
    if not isinstance(parsed, list) or len(parsed) != 2:
        raise AssertionError(f"multi-adapter CLI should print a JSON array: {parsed}")
    for report in parsed:
        assert_security_report(report)


def validate_error_cases() -> None:
    try:
        adpt_v1.inspect_adpt_ssd_layout(SECURITY, max_gap_bytes=-1)
    except ValueError as exc:
        if "max_gap_bytes must be non-negative" not in str(exc):
            raise AssertionError(f"unexpected max_gap_bytes error: {exc}") from exc
    else:
        raise AssertionError("negative max_gap_bytes should fail")

    report = adpt_v1.inspect_adpt_ssd_layout(SECURITY)
    broken = dict(report)
    broken.pop("repack_plan")
    try:
        adpt_v1.validate_ssd_layout_report_v1(broken)
    except ValueError as exc:
        if "missing field: repack_plan" not in str(exc):
            raise AssertionError(f"unexpected missing-field error: {exc}") from exc
    else:
        raise AssertionError("layout report missing repack_plan should fail")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_phrases = (
        "Profile adapter tensor access order",
        "Repack tensor_data by access order",
        "random_reads",
        "estimated_cold_load_ms",
        "python3 flux/tests/adapter_ssd_layout.py",
    )
    missing = [phrase for phrase in required_phrases if phrase not in text]
    if missing:
        raise AssertionError(f"SSD layout doc missing phrases: {missing}")


def main() -> int:
    validate_direct_security_report()
    validate_fragmented_repack_plan()
    validate_cli()
    validate_error_cases()
    validate_doc()
    print("adpt SSD layout validation ok")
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
        print(f"adpt SSD layout validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
