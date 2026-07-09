#!/usr/bin/env python3
"""Validate router benchmark over registry, router, cache, and JSON output."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import make_adpt_fixtures


ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "adapters"
PROMPTS = FIXTURE_ROOT / "router_benchmark_prompts.json"
EXPECTED_SELECTED = FIXTURE_ROOT / "expected_router_benchmark_selected.json"
BENCHMARK = ROOT / "flux" / "tests" / "adapter_router_benchmark.py"
BASE = "qwen2.5-1.5b"
AS_OF = "2026-07-31"
RUNTIME_BACKEND = "mock-adapter-runtime"


def copy_fixture_registry(root: Path) -> None:
    for status in ("stable", "candidate", "archive"):
        source = FIXTURE_ROOT / status
        if source.exists():
            shutil.copytree(source, root / status)


def write_training_fixture(root: Path) -> None:
    metadata = make_adpt_fixtures.metadata(
        name="Training Stable v1",
        adapter_id="training_stable_v1",
        domain="training",
        base=BASE,
        status="stable",
        version="v1",
        valid_from="2026-07-01",
        rank=4,
        dtype="f16",
        confidence=0.84,
        dataset_name="training-synthetic-smoke",
        dataset_rows=8,
        eval_name="training-golden-smoke",
        eval_score=0.88,
        eval_threshold=0.8,
    )
    spec = make_adpt_fixtures.FixtureSpec(
        status_dir="stable",
        filename="training_stable_v1.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec("lora.training.layers.0.attention.wq.a", (4, 4), "lora_a"),
            make_adpt_fixtures.TensorSpec("lora.training.layers.0.attention.wq.b", (4, 4), "lora_b"),
        ),
    )
    path = root / spec.status_dir / spec.filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(make_adpt_fixtures.build_adpt_bytes(spec))


def build_registry(root: Path) -> None:
    copy_fixture_registry(root)
    write_training_fixture(root)


def projection(records: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> list[dict[str, Any]]:
    return [
        {
            "cache_hits": record["cache_hits"],
            "case": record["case"],
            "selected_adapter_ids": record["selected_adapter_ids"],
            "selected_domains": record["selected_domains"],
        }
        for record in records
    ]


def expected_projection() -> list[dict[str, Any]]:
    return json.loads(EXPECTED_SELECTED.read_text(encoding="utf-8"))


def assert_projection_matches(records: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> None:
    actual = projection(records)
    expected = expected_projection()
    if actual != expected:
        raise AssertionError(
            "router benchmark selected adapters differ from golden:\n"
            + json.dumps(actual, indent=2, sort_keys=True)
        )


def assert_router_benchmark_records(records: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> None:
    if len(records) != 5:
        raise AssertionError(f"expected five router benchmark records, got {len(records)}")

    assert_projection_matches(records)
    previous_prompt_hashes: dict[str, str] = {}
    for record in records:
        adpt_v1.validate_router_benchmark_v1_record(record)
        case_name = record["case"]
        selected_ids = record["selected_adapter_ids"]
        if len(selected_ids) != 1:
            raise AssertionError(f"{case_name} expected one selected adapter, got {selected_ids}")
        if record["telemetry"]["router"] != "v1_embedding_stub":
            raise AssertionError(f"{case_name} used unexpected router: {record['telemetry']}")
        if record["telemetry"]["backend"] != "fake-task-embedding-v1":
            raise AssertionError(f"{case_name} used unexpected router backend")
        if record["adapter_benchmarks"][0]["backend"] != RUNTIME_BACKEND:
            raise AssertionError(f"{case_name} used unexpected runtime backend")
        if record["adapter_benchmarks"][0]["adapter"] != selected_ids[0]:
            raise AssertionError(f"{case_name} benchmark adapter differs from selected adapter")
        if record["telemetry"]["cache"]["cache_items"] > 4:
            raise AssertionError(f"{case_name} cache exceeded max_items: {record['telemetry']}")
        if record["adapter_benchmarks"][0]["mapped_mib"] > 0.01:
            raise AssertionError(f"{case_name} fixture mapping unexpectedly large")

        prompt_hash = record["prompt_hash"]
        if case_name == "security_warm":
            if prompt_hash != previous_prompt_hashes.get("security_cold"):
                raise AssertionError("security warm run should reuse the security prompt hash")
            if record["cache_hits"] != [True]:
                raise AssertionError("security warm run should be a cache hit")
        previous_prompt_hashes[case_name] = prompt_hash


def validate_direct_benchmark() -> None:
    with tempfile.TemporaryDirectory(prefix="router-benchmark-") as temp_dir:
        registry_root = Path(temp_dir)
        build_registry(registry_root)
        prompt_cases = adpt_v1.load_router_benchmark_prompt_cases(PROMPTS)
        records = adpt_v1.run_router_benchmark(
            registry_root,
            prompt_cases,
            base_model_id=BASE,
            top_k=1,
            router_kind="embedding",
            backend=RUNTIME_BACKEND,
            max_items=4,
            as_of=AS_OF,
        )
        assert_router_benchmark_records(records)
        parsed = json.loads(adpt_v1.router_benchmark_v1_records_json(records))
        assert_router_benchmark_records(parsed)


def validate_cli_benchmark() -> None:
    with tempfile.TemporaryDirectory(prefix="router-benchmark-cli-") as temp_dir:
        registry_root = Path(temp_dir)
        build_registry(registry_root)
        output = subprocess.check_output(
            [
                sys.executable,
                str(BENCHMARK),
                str(registry_root),
                "--prompt-file",
                str(PROMPTS),
                "--base-model-id",
                BASE,
                "--top-k",
                "1",
                "--router",
                "embedding",
                "--backend",
                RUNTIME_BACKEND,
                "--max-items",
                "4",
                "--as-of",
                AS_OF,
            ],
            text=True,
        )
        assert_router_benchmark_records(json.loads(output))


def validate_prompt_loader_errors() -> None:
    with tempfile.TemporaryDirectory(prefix="router-benchmark-errors-") as temp_dir:
        prompt_file = Path(temp_dir) / "prompts.json"
        prompt_file.write_text(
            json.dumps([{"case": "bad", "prompt": "password", "extra": True}]),
            encoding="utf-8",
        )
        try:
            adpt_v1.load_router_benchmark_prompt_cases(prompt_file)
        except ValueError as exc:
            if "unexpected field: extra" not in str(exc):
                raise AssertionError(f"unexpected prompt loader error: {exc}") from exc
        else:
            raise AssertionError("prompt file with extra field should fail")


def validate_runtime_errors() -> None:
    with tempfile.TemporaryDirectory(prefix="router-benchmark-errors-") as temp_dir:
        registry_root = Path(temp_dir)
        build_registry(registry_root)
        prompt_cases = adpt_v1.load_router_benchmark_prompt_cases(PROMPTS)

        try:
            adpt_v1.run_router_benchmark(
                registry_root,
                prompt_cases,
                base_model_id=BASE,
                top_k=0,
            )
        except ValueError as exc:
            if "top_k must be positive" not in str(exc):
                raise AssertionError(f"unexpected top_k error: {exc}") from exc
        else:
            raise AssertionError("top_k=0 should fail")

        try:
            adpt_v1.run_router_benchmark(
                registry_root,
                prompt_cases,
                base_model_id=BASE,
                max_memory_bytes=1,
                as_of=AS_OF,
            )
        except adpt_v1.ADPTParseError as exc:
            if "exceeds cache max_memory_bytes" not in str(exc):
                raise AssertionError(f"unexpected memory budget error: {exc}") from exc
        else:
            raise AssertionError("undersized cache budget should fail")


def validate_expected_projection_fixture() -> None:
    generated = json.dumps(expected_projection(), indent=2, sort_keys=True) + "\n"
    expected = EXPECTED_SELECTED.read_text(encoding="utf-8")
    if generated != expected:
        raise AssertionError("expected router benchmark selection fixture is not normalized")


def main() -> int:
    validate_expected_projection_fixture()
    validate_direct_benchmark()
    validate_cli_benchmark()
    validate_prompt_loader_errors()
    validate_runtime_errors()
    print("router benchmark validation ok")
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
        print(f"router benchmark validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
