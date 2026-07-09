#!/usr/bin/env python3
"""Validate stable promotion from a passing golden regression report."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import adpt_v1
import golden_regression
import promote_stable


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "flux" / "tests" / "promote_stable.py"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures"
ADAPTER_FIXTURES = FIXTURE_ROOT / "adapters"
PIPELINE_ROOT = FIXTURE_ROOT / "training_pipeline"
RUN_DIR = PIPELINE_ROOT / "dataset_layout" / "runs" / "2026-07-08" / "security"
MANIFEST = RUN_DIR / "candidate_manifest.json"
SOURCE_CANDIDATE = RUN_DIR / "candidate_output" / "candidate.adpt"
SOURCE_STABLE = ADAPTER_FIXTURES / "stable" / "security_stable_v1.adpt"
CREATED_AT = "2026-07-08T00:00:00Z"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_report(
    path: Path,
    *,
    candidate_path: Path,
    stable_path: Path,
    candidate_behavior: str = "exact",
) -> dict[str, Any]:
    report = golden_regression.build_golden_regression_report(
        MANIFEST,
        candidate_adpt=candidate_path,
        stable_adpt=stable_path,
        candidate_behavior=candidate_behavior,
        stable_behavior="exact",
        created_at=CREATED_AT,
    )
    golden_regression.write_golden_regression_report(report, path)
    return report


def build_temp_registry(temp_root: Path) -> tuple[Path, Path, Path]:
    registry = temp_root / "registry"
    stable_dir = registry / "stable"
    candidate_dir = registry / "candidate"
    archive_dir = registry / "archive"
    stable_dir.mkdir(parents=True)
    candidate_dir.mkdir(parents=True)
    archive_dir.mkdir(parents=True)

    stable_path = stable_dir / "security_stable_v1.adpt"
    candidate_path = candidate_dir / "security_candidate_2026-07-08_smoke.adpt"
    shutil.copy2(SOURCE_STABLE, stable_path)
    shutil.copy2(SOURCE_CANDIDATE, candidate_path)
    return registry, candidate_path, stable_path


def validate_promoted_registry() -> None:
    with tempfile.TemporaryDirectory(prefix="stable-promotion-") as temp_dir:
        temp_root = Path(temp_dir)
        registry_root, candidate_path, stable_path = build_temp_registry(temp_root)
        report_path = temp_root / "security_pass_report.json"
        report = write_report(report_path, candidate_path=candidate_path, stable_path=stable_path)

        summary = promote_stable.promote_stable(
            report_path,
            registry_root=registry_root,
            created_at=CREATED_AT,
        )
        if summary["ok"] is not True:
            raise AssertionError(f"promotion summary should be ok: {summary}")
        if summary["promoted"]["adapter_id"] != report["candidate"]["adapter_id"]:
            raise AssertionError(f"promoted adapter mismatch: {summary['promoted']}")
        if summary["archived"]["adapter_id"] != report["stable"]["adapter_id"]:
            raise AssertionError(f"archived adapter mismatch: {summary['archived']}")
        if len(summary["removed"]) != 2:
            raise AssertionError(f"promotion should remove candidate and previous stable: {summary}")
        if candidate_path.exists():
            raise AssertionError("candidate source should be moved out of candidate tier")
        if stable_path.exists():
            raise AssertionError("previous stable source should be moved out of stable tier")

        promoted_path = registry_root / "stable" / "security_candidate_2026-07-08_smoke.adpt"
        archived_path = registry_root / "archive" / "security_stable_v1.adpt"
        promoted = adpt_v1.parse_adpt(promoted_path)
        archived = adpt_v1.parse_adpt(archived_path)
        if promoted.metadata["status"] != "stable":
            raise AssertionError(f"promoted status mismatch: {promoted.metadata}")
        if promoted.metadata["supersedes"] != ["security_stable_v1"]:
            raise AssertionError(f"promoted supersedes mismatch: {promoted.metadata['supersedes']}")
        if promoted.metadata["eval_score"] != {
            "name": "contract_exact_smoke",
            "score": 1.0,
            "threshold": 0.75,
            "passed": True,
        }:
            raise AssertionError(f"promoted eval_score mismatch: {promoted.metadata['eval_score']}")
        if archived.metadata["status"] != "archive":
            raise AssertionError(f"archived status mismatch: {archived.metadata}")

        registry = adpt_v1.AdapterRegistry.scan(registry_root)
        latest = registry.latest_stable("security", "qwen2.5-1.5b", as_of="2026-07-08")
        if latest.adapter_id != "security_candidate_2026-07-08_smoke":
            raise AssertionError(f"latest stable did not switch after promote: {latest.adapter_id}")
        if [entry.adapter_id for entry in registry.query(status="candidate")] != []:
            raise AssertionError("candidate tier should be empty after promotion")
        if [entry.adapter_id for entry in registry.query(status="archive")] != ["security_stable_v1"]:
            raise AssertionError("archive tier should contain previous stable")
        if summary["latest_stable"]["adapter_id"] != latest.adapter_id:
            raise AssertionError(f"summary latest stable mismatch: {summary['latest_stable']}")


def validate_cli_and_blocked_report() -> None:
    with tempfile.TemporaryDirectory(prefix="stable-promotion-cli-") as temp_dir:
        temp_root = Path(temp_dir)
        registry_root, candidate_path, stable_path = build_temp_registry(temp_root)
        report_path = temp_root / "security_pass_report.json"
        write_report(report_path, candidate_path=candidate_path, stable_path=stable_path)
        output_path = temp_root / "promotion_summary.json"

        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(report_path),
                "--registry-root",
                str(registry_root),
                "--output",
                str(output_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(f"promotion CLI failed: {proc.stderr}")
        summary = load_json(output_path)
        if summary["summary_kind"] != "stable_promotion" or summary["ok"] is not True:
            raise AssertionError(f"unexpected CLI summary: {summary}")

    with tempfile.TemporaryDirectory(prefix="stable-promotion-blocked-") as temp_dir:
        temp_root = Path(temp_dir)
        registry_root, candidate_path, stable_path = build_temp_registry(temp_root)
        report_path = temp_root / "security_blocked_report.json"
        write_report(
            report_path,
            candidate_path=candidate_path,
            stable_path=stable_path,
            candidate_behavior="miss-first",
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(report_path),
                "--registry-root",
                str(registry_root),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 2:
            raise AssertionError(f"blocked report should exit 2, got {proc.returncode}: {proc.stderr}")
        if "promotion report blocks stable promotion" not in proc.stderr:
            raise AssertionError(f"blocked stderr missing message: {proc.stderr}")
        if not candidate_path.exists() or not stable_path.exists():
            raise AssertionError("blocked promotion should not mutate registry files")


def validate_registry_local_guard() -> None:
    with tempfile.TemporaryDirectory(prefix="stable-promotion-local-") as temp_dir:
        temp_root = Path(temp_dir)
        registry_root, _candidate_path, stable_path = build_temp_registry(temp_root)
        report_path = temp_root / "outside_candidate_report.json"
        write_report(report_path, candidate_path=SOURCE_CANDIDATE, stable_path=stable_path)
        try:
            promote_stable.promote_stable(report_path, registry_root=registry_root)
        except promote_stable.PromoteStableError as exc:
            if "registry-local paths" not in str(exc):
                raise AssertionError(f"unexpected registry-local guard error: {exc}") from exc
        else:
            raise AssertionError("candidate outside registry candidate tier should fail")


def main() -> int:
    validate_promoted_registry()
    validate_cli_and_blocked_report()
    validate_registry_local_guard()
    print("stable promotion validation ok")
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
        adpt_v1.ADPTParseError,
        golden_regression.GoldenRegressionError,
        promote_stable.PromoteStableError,
    ) as exc:
        print(f"stable promotion validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
