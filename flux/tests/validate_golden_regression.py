#!/usr/bin/env python3
"""Validate deterministic golden regression reports and promotion blocking."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import golden_regression


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs" / "golden_regression_report.schema.json"
DOC = ROOT / "docs" / "golden-regression-contract.md"
SCRIPT = ROOT / "flux" / "tests" / "golden_regression.py"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "training_pipeline"
RUN_DIR = FIXTURE_ROOT / "dataset_layout" / "runs" / "2026-07-08" / "security"
MANIFEST = RUN_DIR / "candidate_manifest.json"
CANDIDATE = RUN_DIR / "candidate_output" / "candidate.adpt"
STABLE = ROOT / "flux" / "tests" / "fixtures" / "adapters" / "stable" / "security_stable_v1.adpt"
EXPECTED_PASS = FIXTURE_ROOT / "golden_regression" / "expected_security_pass_report.json"
EXPECTED_FAIL = FIXTURE_ROOT / "golden_regression" / "expected_security_fail_report.json"
CREATED_AT = "2026-07-08T00:00:00Z"


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_report(*, candidate_behavior: str) -> dict[str, Any]:
    return golden_regression.build_golden_regression_report(
        rel(MANIFEST),
        candidate_adpt=rel(CANDIDATE),
        stable_adpt=rel(STABLE),
        candidate_behavior=candidate_behavior,
        stable_behavior="exact",
        created_at=CREATED_AT,
    )


def validate_doc_and_schema() -> None:
    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "candidate_manifest.json",
        "case_id",
        "input",
        "expected",
        "domain",
        "promotion_blocked",
        "docs/golden_regression_report.schema.json",
    )
    missing_terms = [term for term in required_terms if term not in text]
    if missing_terms:
        raise AssertionError(f"golden regression doc missing terms: {missing_terms}")

    schema = load_json(SCHEMA)
    if schema.get("required") != list(golden_regression.REPORT_FIELDS):
        raise AssertionError("golden regression schema required fields mismatch")
    properties = schema.get("properties", {})
    missing_properties = set(golden_regression.REPORT_FIELDS) - set(properties)
    if missing_properties:
        raise AssertionError(f"golden regression schema missing properties: {sorted(missing_properties)}")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("golden regression schema must reject top-level additional properties")


def validate_pass_fixture() -> None:
    report = build_report(candidate_behavior="exact")
    golden_regression.validate_golden_regression_report(report)
    if report["eval"]["promotion_blocked"]:
        raise AssertionError("exact candidate output should allow promotion")
    if report["eval"]["candidate_score"] != 1.0 or report["eval"]["stable_score"] != 1.0:
        raise AssertionError(f"unexpected pass scores: {report['eval']}")
    generated = golden_regression.golden_regression_report_json(report)
    if generated != EXPECTED_PASS.read_text(encoding="utf-8"):
        raise AssertionError("golden regression pass report differs from fixture")


def validate_fail_fixture_and_blocking() -> None:
    report = build_report(candidate_behavior="miss-first")
    golden_regression.validate_golden_regression_report(report)
    eval_summary = report["eval"]
    if eval_summary["promotion_blocked"] is not True:
        raise AssertionError("miss-first candidate output should block promotion")
    expected_reasons = [
        "candidate_score_below_threshold",
        "candidate_regressed_against_stable",
        "case_level_regression",
    ]
    if eval_summary["block_reasons"] != expected_reasons:
        raise AssertionError(f"unexpected block reasons: {eval_summary['block_reasons']}")
    generated = golden_regression.golden_regression_report_json(report)
    if generated != EXPECTED_FAIL.read_text(encoding="utf-8"):
        raise AssertionError("golden regression fail report differs from fixture")


def validate_cli() -> None:
    pass_output = subprocess.check_output(
        [
            sys.executable,
            str(SCRIPT),
            rel(MANIFEST),
            "--candidate-adpt",
            rel(CANDIDATE),
            "--stable-adpt",
            rel(STABLE),
        ],
        cwd=ROOT,
        text=True,
    )
    golden_regression.validate_golden_regression_report(json.loads(pass_output))

    with tempfile.TemporaryDirectory(prefix="golden-regression-") as temp_dir:
        output_path = Path(temp_dir) / "blocked.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                rel(MANIFEST),
                "--candidate-adpt",
                rel(CANDIDATE),
                "--stable-adpt",
                rel(STABLE),
                "--candidate-output",
                "miss-first",
                "--output",
                str(output_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 2:
            raise AssertionError(f"failing regression should exit 2, got {proc.returncode}: {proc.stderr}")
        if "golden regression blocked promotion" not in proc.stderr:
            raise AssertionError(f"blocked CLI stderr missing promotion message: {proc.stderr}")
        written = load_json(output_path)
        golden_regression.validate_golden_regression_report(written)
        if written["eval"]["promotion_blocked"] is not True:
            raise AssertionError("blocked CLI report should set promotion_blocked")


def validate_input_errors() -> None:
    try:
        golden_regression.load_golden_cases(STABLE, domain="security")
    except (golden_regression.GoldenRegressionError, UnicodeDecodeError):
        pass
    else:
        raise AssertionError("binary ADPT should not load as golden JSONL")

    report = build_report(candidate_behavior="exact")
    bad = dict(report)
    bad["eval"] = dict(report["eval"])
    bad["eval"]["promotion_blocked"] = True
    try:
        golden_regression.validate_golden_regression_report(bad)
    except golden_regression.GoldenRegressionError as exc:
        if "promotion_blocked must be inverse of passed" not in str(exc):
            raise AssertionError(f"unexpected invalid report error: {exc}") from exc
    else:
        raise AssertionError("inconsistent promotion_blocked report should fail")


def main() -> int:
    validate_doc_and_schema()
    validate_pass_fixture()
    validate_fail_fixture_and_blocking()
    validate_cli()
    validate_input_errors()
    print("golden regression validation ok")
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
        golden_regression.GoldenRegressionError,
    ) as exc:
        print(f"golden regression validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
