#!/usr/bin/env python3
"""Validate v0 training dataset layout fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "training-pipeline-dataset-layout.md"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "training_pipeline" / "dataset_layout"
DOMAINS = ("security", "code")
RUN_DATE = "2026-07-08"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AssertionError(f"{path}:{line_number} is not valid JSONL: {exc}") from exc
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            rows.append(value)
    if not rows:
        raise AssertionError(f"{path} must contain at least one JSONL row")
    return rows


def require_non_empty_string(row: dict[str, Any], field: str, path: Path) -> None:
    if not isinstance(row.get(field), str) or not row[field]:
        raise AssertionError(f"{path} row missing non-empty string field: {field}")


def validate_doc() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "data/domains/<domain>/raw",
        "golden/<domain>",
        "runs/<date>/<domain>",
        "run_config.json",
        "flux/tests/fixtures/training_pipeline/dataset_layout/",
    )
    missing = [term for term in required_terms if term not in text]
    if missing:
        raise AssertionError(f"dataset layout doc missing terms: {missing}")


def validate_domain(domain: str) -> None:
    raw_dir = FIXTURE_ROOT / "data" / "domains" / domain / "raw"
    golden_dir = FIXTURE_ROOT / "golden" / domain
    run_dir = FIXTURE_ROOT / "runs" / RUN_DATE / domain

    for directory in (raw_dir, golden_dir, run_dir):
        if not directory.is_dir():
            raise AssertionError(f"required dataset layout directory missing: {directory}")

    raw_files = sorted(raw_dir.glob("*.jsonl"))
    golden_files = sorted(golden_dir.glob("*.jsonl"))
    if len(raw_files) != 1:
        raise AssertionError(f"expected one raw JSONL fixture for {domain}, got {raw_files}")
    if len(golden_files) != 1:
        raise AssertionError(f"expected one golden JSONL fixture for {domain}, got {golden_files}")

    for row in load_jsonl(raw_files[0]):
        for field in ("source_id", "prompt", "response"):
            require_non_empty_string(row, field, raw_files[0])

    for row in load_jsonl(golden_files[0]):
        for field in ("case_id", "input", "expected", "domain"):
            require_non_empty_string(row, field, golden_files[0])
        if row["domain"] != domain:
            raise AssertionError(f"{golden_files[0]} row domain mismatch: {row}")

    run_config_path = run_dir / "run_config.json"
    with run_config_path.open("r", encoding="utf-8") as handle:
        run_config = json.load(handle)
    required_run_fields = {
        "base_model_id",
        "domain",
        "golden_set",
        "output_dir",
        "raw_dataset",
        "run_date",
    }
    missing = sorted(required_run_fields - set(run_config))
    if missing:
        raise AssertionError(f"{run_config_path} missing field: {missing[0]}")
    extra = sorted(set(run_config) - required_run_fields)
    if extra:
        raise AssertionError(f"{run_config_path} has unexpected field: {extra[0]}")
    if run_config["domain"] != domain:
        raise AssertionError(f"{run_config_path} domain mismatch: {run_config}")
    if run_config["run_date"] != RUN_DATE:
        raise AssertionError(f"{run_config_path} run_date mismatch: {run_config}")

    raw_target = (run_dir / run_config["raw_dataset"]).resolve()
    golden_target = (run_dir / run_config["golden_set"]).resolve()
    if raw_target != raw_files[0].resolve():
        raise AssertionError(f"{run_config_path} raw_dataset target mismatch: {raw_target}")
    if golden_target != golden_files[0].resolve():
        raise AssertionError(f"{run_config_path} golden_set target mismatch: {golden_target}")


def main() -> int:
    validate_doc()
    if not FIXTURE_ROOT.is_dir():
        raise AssertionError(f"dataset fixture root missing: {FIXTURE_ROOT}")
    for domain in DOMAINS:
        validate_domain(domain)
    print("training dataset layout validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"training dataset layout validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
