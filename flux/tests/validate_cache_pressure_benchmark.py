#!/usr/bin/env python3
"""Validate AdapterCache pressure benchmark JSON and eviction behavior."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import adpt_v1


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
SECURITY = FIXTURE_ROOT / "stable" / "security_stable_v1.adpt"
CODE = FIXTURE_ROOT / "candidate" / "code_candidate_v1.adpt"
FLUX = FIXTURE_ROOT / "archive" / "flux_archive_v1.adpt"
BENCHMARK = ROOT / "flux" / "tests" / "adapter_cache_pressure_benchmark.py"
PROMPT = "Explain safe password hashing and Flux runtime adapter routing."
BACKEND = "mock-adapter-runtime"


def pressure_sequence() -> tuple[Path, ...]:
    return (SECURITY, CODE, SECURITY, FLUX)


def memory_budget() -> int:
    return SECURITY.stat().st_size + FLUX.stat().st_size


def assert_pressure_record(record: dict[str, Any]) -> None:
    adpt_v1.validate_cache_pressure_benchmark_v1_record(record)
    events = record["events"]
    if [event["adapter"] for event in events] != [
        "security_stable_v1",
        "code_candidate_v1",
        "security_stable_v1",
        "flux_archive_v1",
    ]:
        raise AssertionError("unexpected cache pressure adapter sequence")
    if [event["cache_hit"] for event in events] != [False, False, True, False]:
        raise AssertionError("cache pressure benchmark should include one warm hit")
    if events[-1]["evicted_adapters"] != ["code_candidate_v1"]:
        raise AssertionError(f"unexpected eviction event: {events[-1]}")
    if events[-1]["evictions"] != 1:
        raise AssertionError(f"unexpected eviction count: {events[-1]}")

    final = record["final"]
    if final["active_adapters"] != ["security_stable_v1", "flux_archive_v1"]:
        raise AssertionError(f"unexpected final cache order: {final}")
    if final["cache_items"] != 2:
        raise AssertionError(f"unexpected final cache item count: {final}")
    if final["mapped_bytes"] != memory_budget():
        raise AssertionError(f"unexpected final mapped bytes: {final}")
    if final["within_max_items"] is not True or final["within_max_memory"] is not True:
        raise AssertionError(f"final cache state exceeded budget: {final}")


def validate_direct_benchmark() -> None:
    record = adpt_v1.run_cache_pressure_benchmark(
        pressure_sequence(),
        prompt=PROMPT,
        backend=BACKEND,
        max_items=2,
        max_memory_bytes=memory_budget(),
    )
    assert_pressure_record(record)
    parsed = json.loads(adpt_v1.cache_pressure_benchmark_v1_json(record))
    assert_pressure_record(parsed)


def validate_cli_benchmark() -> None:
    output = subprocess.check_output(
        [
            sys.executable,
            str(BENCHMARK),
            str(SECURITY),
            str(CODE),
            str(SECURITY),
            str(FLUX),
            "--prompt",
            PROMPT,
            "--backend",
            BACKEND,
            "--max-items",
            "2",
            "--max-memory-bytes",
            str(memory_budget()),
        ],
        text=True,
    )
    assert_pressure_record(json.loads(output))


def validate_error_cases() -> None:
    try:
        adpt_v1.run_cache_pressure_benchmark(
            (SECURITY,),
            prompt=PROMPT,
            max_items=1,
            max_memory_bytes=SECURITY.stat().st_size,
        )
    except ValueError as exc:
        if "at least two distinct adapters" not in str(exc):
            raise AssertionError(f"unexpected distinct-adapter error: {exc}") from exc
    else:
        raise AssertionError("single adapter cache pressure run should fail")

    try:
        adpt_v1.run_cache_pressure_benchmark(
            (SECURITY, CODE),
            prompt=PROMPT,
            max_items=0,
            max_memory_bytes=memory_budget(),
        )
    except ValueError as exc:
        if "max_items must be positive" not in str(exc):
            raise AssertionError(f"unexpected max_items error: {exc}") from exc
    else:
        raise AssertionError("max_items=0 should fail")

    try:
        adpt_v1.run_cache_pressure_benchmark(
            (SECURITY, CODE),
            prompt=PROMPT,
            max_items=2,
            max_memory_bytes=1,
        )
    except adpt_v1.ADPTParseError as exc:
        if "exceeds cache max_memory_bytes" not in str(exc):
            raise AssertionError(f"unexpected undersized-budget error: {exc}") from exc
    else:
        raise AssertionError("undersized memory budget should fail")


def main() -> int:
    validate_direct_benchmark()
    validate_cli_benchmark()
    validate_error_cases()
    print("cache pressure benchmark validation ok")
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
        print(f"cache pressure benchmark validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
