#!/usr/bin/env python3
"""Validate adapter-aware scheduling simulation and report JSON."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "flux" / "tests" / "adapter_aware_scheduler.py"
EXPECTED = ROOT / "flux" / "tests" / "fixtures" / "adapters" / (
    "expected_adapter_aware_scheduler_metrics.json"
)
DOC = ROOT / "docs" / "adapter-aware-scheduling.md"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def metrics_projection(report: dict[str, Any]) -> dict[str, Any]:
    return {
        "adapter_aware": report["adapter_aware"]["metrics"],
        "baseline": report["baseline"]["metrics"],
        "improvement": report["improvement"],
    }


def expected_metrics() -> dict[str, Any]:
    return load_json(EXPECTED)


def assert_metrics_match(report: dict[str, Any]) -> None:
    actual = metrics_projection(report)
    expected = expected_metrics()
    if actual != expected:
        raise AssertionError(
            "adapter-aware scheduler metrics differ from golden:\n"
            + json.dumps(actual, indent=2, sort_keys=True)
        )


def validate_expected_fixture_normalized() -> None:
    normalized = json.dumps(expected_metrics(), indent=2, sort_keys=True) + "\n"
    if EXPECTED.read_text(encoding="utf-8") != normalized:
        raise AssertionError("adapter-aware scheduler metrics fixture is not normalized")


def validate_direct_simulation() -> None:
    report = adpt_v1.run_adapter_scheduler_simulation()
    adpt_v1.validate_adapter_scheduler_report_v1(report)
    assert_metrics_match(report)

    improvement = report["improvement"]
    if not improvement["lower_p95"] or not improvement["lower_p99"]:
        raise AssertionError(f"adapter-aware scheduler did not lower tail wait: {improvement}")
    if report["adapter_aware"]["metrics"]["cold_load_events"] >= report["baseline"]["metrics"][
        "cold_load_events"
    ]:
        raise AssertionError("adapter-aware scheduler should reduce cold load events")
    if report["adapter_aware"]["metrics"]["batches"] >= report["baseline"]["metrics"]["batches"]:
        raise AssertionError("adapter-aware scheduler should group requests into fewer batches")

    aware_order = [event["request_id"] for event in report["adapter_aware"]["timeline"]]
    fifo_order = [event["request_id"] for event in report["baseline"]["timeline"]]
    if fifo_order[1] != "code_000":
        raise AssertionError("FIFO baseline should expose cold code_000 head-of-line blocking")
    if aware_order.index("code_000") <= aware_order.index("security_003"):
        raise AssertionError("adapter-aware scheduler should run warm security work before cold code")


def validate_cli_simulation() -> None:
    output = subprocess.check_output([sys.executable, str(CLI)], text=True)
    report = json.loads(output)
    adpt_v1.validate_adapter_scheduler_report_v1(report)
    assert_metrics_match(report)


def validate_workload_loader_and_cli_file() -> None:
    with tempfile.TemporaryDirectory(prefix="adapter-aware-scheduler-") as temp_dir:
        workload_file = Path(temp_dir) / "workload.json"
        workload_file.write_text(
            json.dumps(
                [
                    {
                        "request_id": "security_smoke",
                        "arrival_ms": 0,
                        "adapter_ids": ["security_stable_v1"],
                        "service_ms": 3,
                    },
                    {
                        "request_id": "code_smoke",
                        "arrival_ms": 1,
                        "adapter_ids": ["code_candidate_v1"],
                        "service_ms": 2,
                    },
                    {
                        "request_id": "security_smoke_2",
                        "arrival_ms": 2,
                        "adapter_ids": ["security_stable_v1"],
                        "service_ms": 3,
                    },
                ],
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        workload = adpt_v1.load_adapter_scheduler_workload(workload_file)
        report = adpt_v1.run_adapter_scheduler_simulation(workload)
        adpt_v1.validate_adapter_scheduler_report_v1(report)

        output = subprocess.check_output(
            [
                sys.executable,
                str(CLI),
                "--workload-file",
                str(workload_file),
                "--cache-capacity",
                "1",
            ],
            text=True,
        )
        adpt_v1.validate_adapter_scheduler_report_v1(json.loads(output))


def validate_error_paths() -> None:
    try:
        adpt_v1.run_adapter_scheduler_simulation(cache_capacity=0)
    except ValueError as exc:
        if "cache_capacity must be positive" not in str(exc):
            raise AssertionError(f"unexpected cache_capacity error: {exc}") from exc
    else:
        raise AssertionError("cache_capacity=0 should fail")

    bad_workload = (
        adpt_v1.SchedulerRequest("unknown_adapter", 0.0, ("missing_adapter_v1",), 1.0),
    )
    try:
        adpt_v1.run_adapter_scheduler_simulation(bad_workload)
    except ValueError as exc:
        if "missing cold load cost for adapter" not in str(exc):
            raise AssertionError(f"unexpected missing cold-load error: {exc}") from exc
    else:
        raise AssertionError("unknown adapter cold load should fail")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    for phrase in (
        "group requests by selected adapter set",
        "avoid head-of-line blocking",
        "cold adapters",
        "P95",
        "P99",
        "fairness",
        "synthetic workload",
    ):
        if phrase not in text:
            raise AssertionError(f"adapter-aware scheduling doc missing phrase: {phrase}")


def main() -> int:
    validate_expected_fixture_normalized()
    validate_direct_simulation()
    validate_cli_simulation()
    validate_workload_loader_and_cli_file()
    validate_error_paths()
    validate_doc()
    print("adapter-aware scheduler validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        AssertionError,
        OSError,
        ValueError,
        json.JSONDecodeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"adapter-aware scheduler validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
