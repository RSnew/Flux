#!/usr/bin/env python3
"""Run deterministic golden regression between a candidate and current stable ADPT."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import adpt_v1
import candidate_to_adpt


REPORT_FIELDS = (
    "schema_version",
    "report_kind",
    "created_at",
    "manifest_path",
    "run_id",
    "domain",
    "base_model_id",
    "candidate",
    "stable",
    "eval",
    "cases",
)

ADAPTER_SUMMARY_FIELDS = (
    "adapter_id",
    "path",
    "status",
    "version",
    "score",
    "matched_cases",
    "total_cases",
)

EVAL_FIELDS = (
    "eval_name",
    "metric",
    "golden_set",
    "threshold",
    "candidate_score",
    "stable_score",
    "score_delta",
    "passed",
    "promotion_blocked",
    "decision",
    "block_reasons",
)

CASE_FIELDS = (
    "case_id",
    "domain",
    "prompt_hash",
    "expected_hash",
    "candidate_output",
    "stable_output",
    "candidate_match",
    "stable_match",
    "candidate_regressed",
)

GOLDEN_CASE_FIELDS = ("case_id", "input", "expected", "domain")
OUTPUT_BEHAVIORS = ("exact", "miss-first", "miss-all")


class GoldenRegressionError(Exception):
    """Raised when golden regression input or output is invalid."""


@dataclass(frozen=True)
class GoldenCase:
    case_id: str
    input: str
    expected: str
    domain: str
    index: int


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise GoldenRegressionError(f"invalid JSON: {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_match_text(value: str) -> str:
    return " ".join(value.strip().lower().split())


def require_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise GoldenRegressionError(f"{label} must be an object")
    return value


def require_exact_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise GoldenRegressionError(f"{label} missing field: {missing[0]}")
    extra = sorted(set(value) - set(fields))
    if extra:
        raise GoldenRegressionError(f"{label} unexpected field: {extra[0]}")


def load_golden_cases(path: str | Path, *, domain: str) -> tuple[GoldenCase, ...]:
    golden_path = Path(path)
    cases: list[GoldenCase] = []
    seen_ids: set[str] = set()
    with golden_path.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise GoldenRegressionError(
                    f"invalid golden JSONL: {golden_path}:{line_number}: {exc}"
                ) from exc
            item = require_object(raw, f"{golden_path}:{line_number}")
            require_exact_fields(item, GOLDEN_CASE_FIELDS, f"{golden_path}:{line_number}")
            if item["domain"] != domain:
                raise GoldenRegressionError(
                    f"{golden_path}:{line_number} domain mismatch: {item['domain']} != {domain}"
                )
            case_id = item["case_id"]
            if not isinstance(case_id, str) or not case_id:
                raise GoldenRegressionError(f"{golden_path}:{line_number} case_id must be non-empty")
            if case_id in seen_ids:
                raise GoldenRegressionError(f"duplicate golden case_id: {case_id}")
            seen_ids.add(case_id)
            for field in ("input", "expected", "domain"):
                if not isinstance(item[field], str) or not item[field]:
                    raise GoldenRegressionError(
                        f"{golden_path}:{line_number} {field} must be non-empty"
                    )
            cases.append(
                GoldenCase(
                    case_id=case_id,
                    input=item["input"],
                    expected=item["expected"],
                    domain=item["domain"],
                    index=len(cases),
                )
            )
    if not cases:
        raise GoldenRegressionError(f"golden set is empty: {golden_path}")
    return tuple(cases)


def resolve_manifest_golden_path(manifest_path: Path, manifest: dict[str, Any]) -> Path:
    dataset = require_object(manifest.get("dataset"), "manifest.dataset")
    golden_set = dataset.get("golden_set")
    if not isinstance(golden_set, str) or not golden_set:
        raise GoldenRegressionError("manifest.dataset.golden_set must be a non-empty string")
    return (manifest_path.parent / golden_set).resolve(strict=False)


def validate_manifest_and_inputs(
    manifest_path: Path,
    manifest: dict[str, Any],
    candidate: adpt_v1.ADPTPackage,
    stable: adpt_v1.ADPTPackage,
    golden_path: Path,
) -> None:
    try:
        candidate_to_adpt.validate_manifest_for_conversion(manifest)
    except candidate_to_adpt.CandidateConversionError as exc:
        raise GoldenRegressionError(str(exc)) from exc

    if sha256_file(golden_path) != manifest["dataset"]["golden_set_sha256"]:
        raise GoldenRegressionError("golden_set_sha256 does not match manifest dataset")

    candidate_metadata = candidate.metadata
    stable_metadata = stable.metadata
    expected_candidate = {
        "adapter_id": manifest["candidate_id"],
        "domain": manifest["domain"],
        "base": manifest["base_model_id"],
        "status": "candidate",
        "rank": manifest["rank"],
        "dtype": manifest["dtype"],
    }
    for field, expected in expected_candidate.items():
        actual = candidate_metadata[field]
        if actual != expected:
            raise GoldenRegressionError(
                f"candidate metadata.{field} mismatch: expected {expected!r}, got {actual!r}"
            )

    if stable_metadata["status"] != "stable":
        raise GoldenRegressionError(f"stable adapter status must be stable, got {stable_metadata['status']}")
    for field in ("domain", "base", "dtype"):
        stable_value = stable_metadata[field]
        candidate_value = candidate_metadata[field]
        if stable_value != candidate_value:
            raise GoldenRegressionError(
                f"stable/candidate metadata.{field} mismatch: {stable_value!r} != {candidate_value!r}"
            )
    if stable.header.rank <= 0 or candidate.header.rank <= 0:
        raise GoldenRegressionError("candidate and stable adapter ranks must be positive")
    if not manifest_path.is_file():
        raise GoldenRegressionError(f"manifest path is not a file: {manifest_path}")


def mock_output(case: GoldenCase, *, behavior: str) -> str:
    if behavior not in OUTPUT_BEHAVIORS:
        raise GoldenRegressionError(f"unsupported mock output behavior: {behavior}")
    if behavior == "exact":
        return case.expected
    if behavior == "miss-first" and case.index == 0:
        return f"mock miss for {case.case_id}"
    if behavior == "miss-all":
        return f"mock miss for {case.case_id}"
    return case.expected


def score_cases(
    cases: tuple[GoldenCase, ...],
    *,
    candidate_behavior: str,
    stable_behavior: str,
) -> tuple[list[dict[str, Any]], int, int]:
    records: list[dict[str, Any]] = []
    candidate_matches = 0
    stable_matches = 0
    for case in cases:
        candidate_output = mock_output(case, behavior=candidate_behavior)
        stable_output = mock_output(case, behavior=stable_behavior)
        expected = normalize_match_text(case.expected)
        candidate_match = normalize_match_text(candidate_output) == expected
        stable_match = normalize_match_text(stable_output) == expected
        candidate_matches += int(candidate_match)
        stable_matches += int(stable_match)
        record = {
            "case_id": case.case_id,
            "domain": case.domain,
            "prompt_hash": sha256_text(case.input),
            "expected_hash": sha256_text(case.expected),
            "candidate_output": candidate_output,
            "stable_output": stable_output,
            "candidate_match": candidate_match,
            "stable_match": stable_match,
            "candidate_regressed": bool(stable_match and not candidate_match),
        }
        records.append({field: record[field] for field in CASE_FIELDS})
    return records, candidate_matches, stable_matches


def adapter_summary(
    package: adpt_v1.ADPTPackage,
    *,
    path: str,
    score: float,
    matched_cases: int,
    total_cases: int,
) -> dict[str, Any]:
    metadata = package.metadata
    summary = {
        "adapter_id": metadata["adapter_id"],
        "path": path,
        "status": metadata["status"],
        "version": metadata["version"],
        "score": score,
        "matched_cases": matched_cases,
        "total_cases": total_cases,
    }
    return {field: summary[field] for field in ADAPTER_SUMMARY_FIELDS}


def build_golden_regression_report(
    manifest_path: str | Path,
    *,
    candidate_adpt: str | Path,
    stable_adpt: str | Path,
    candidate_behavior: str = "exact",
    stable_behavior: str = "exact",
    created_at: str = "2026-07-08T00:00:00Z",
) -> dict[str, Any]:
    manifest_display = Path(manifest_path).as_posix()
    candidate_display = Path(candidate_adpt).as_posix()
    stable_display = Path(stable_adpt).as_posix()
    manifest_file = Path(manifest_path)
    manifest = require_object(load_json(manifest_file), "manifest")
    golden_path = resolve_manifest_golden_path(manifest_file, manifest)
    candidate = adpt_v1.parse_adpt(candidate_adpt)
    stable = adpt_v1.parse_adpt(stable_adpt)
    validate_manifest_and_inputs(manifest_file, manifest, candidate, stable, golden_path)

    cases = load_golden_cases(golden_path, domain=manifest["domain"])
    case_records, candidate_matches, stable_matches = score_cases(
        cases,
        candidate_behavior=candidate_behavior,
        stable_behavior=stable_behavior,
    )
    total_cases = len(cases)
    candidate_score = round(candidate_matches / total_cases, 6)
    stable_score = round(stable_matches / total_cases, 6)
    threshold = round(float(manifest["eval_config"].get("min_score", 0.0)), 6)

    block_reasons: list[str] = []
    if candidate_score < threshold:
        block_reasons.append("candidate_score_below_threshold")
    if candidate_score < stable_score:
        block_reasons.append("candidate_regressed_against_stable")
    if any(case["candidate_regressed"] for case in case_records):
        block_reasons.append("case_level_regression")

    passed = not block_reasons
    eval_summary = {
        "eval_name": str(manifest["eval_config"].get("metric", "golden_regression_v0")),
        "metric": "exact_contract_match_v0",
        "golden_set": manifest["dataset"]["golden_set"],
        "threshold": threshold,
        "candidate_score": candidate_score,
        "stable_score": stable_score,
        "score_delta": round(candidate_score - stable_score, 6),
        "passed": passed,
        "promotion_blocked": not passed,
        "decision": "promote_allowed" if passed else "blocked",
        "block_reasons": block_reasons,
    }

    report = {
        "schema_version": 1,
        "report_kind": "golden_regression_report",
        "created_at": created_at,
        "manifest_path": manifest_display,
        "run_id": manifest["run_id"],
        "domain": manifest["domain"],
        "base_model_id": manifest["base_model_id"],
        "candidate": adapter_summary(
            candidate,
            path=candidate_display,
            score=candidate_score,
            matched_cases=candidate_matches,
            total_cases=total_cases,
        ),
        "stable": adapter_summary(
            stable,
            path=stable_display,
            score=stable_score,
            matched_cases=stable_matches,
            total_cases=total_cases,
        ),
        "eval": {field: eval_summary[field] for field in EVAL_FIELDS},
        "cases": case_records,
    }
    ordered = {field: report[field] for field in REPORT_FIELDS}
    validate_golden_regression_report(ordered)
    return ordered


def validate_score(value: Any, label: str) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise GoldenRegressionError(f"{label} must be numeric")
    if value < 0.0 or value > 1.0:
        raise GoldenRegressionError(f"{label} must be between 0 and 1")


def validate_adapter_summary(value: Any, label: str, total_cases: int) -> None:
    summary = require_object(value, label)
    require_exact_fields(summary, ADAPTER_SUMMARY_FIELDS, label)
    for field in ("adapter_id", "path", "status", "version"):
        if not isinstance(summary[field], str) or not summary[field]:
            raise GoldenRegressionError(f"{label}.{field} must be a non-empty string")
    validate_score(summary["score"], f"{label}.score")
    for field in ("matched_cases", "total_cases"):
        if not isinstance(summary[field], int) or isinstance(summary[field], bool):
            raise GoldenRegressionError(f"{label}.{field} must be an integer")
        if summary[field] < 0:
            raise GoldenRegressionError(f"{label}.{field} must be non-negative")
    if summary["total_cases"] != total_cases:
        raise GoldenRegressionError(f"{label}.total_cases does not match cases length")
    if summary["matched_cases"] > summary["total_cases"]:
        raise GoldenRegressionError(f"{label}.matched_cases exceeds total_cases")
    expected_score = round(summary["matched_cases"] / summary["total_cases"], 6)
    if summary["score"] != expected_score:
        raise GoldenRegressionError(f"{label}.score does not match matched_cases/total_cases")


def validate_case_record(value: Any, label: str) -> None:
    record = require_object(value, label)
    require_exact_fields(record, CASE_FIELDS, label)
    for field in ("case_id", "domain", "prompt_hash", "expected_hash"):
        if not isinstance(record[field], str) or not record[field]:
            raise GoldenRegressionError(f"{label}.{field} must be a non-empty string")
    for field in ("prompt_hash", "expected_hash"):
        if len(record[field]) != 64 or any(char not in "0123456789abcdef" for char in record[field]):
            raise GoldenRegressionError(f"{label}.{field} must be a 64-char sha256 hex string")
    for field in ("candidate_output", "stable_output"):
        if not isinstance(record[field], str):
            raise GoldenRegressionError(f"{label}.{field} must be a string")
    for field in ("candidate_match", "stable_match", "candidate_regressed"):
        if not isinstance(record[field], bool):
            raise GoldenRegressionError(f"{label}.{field} must be boolean")
    if record["candidate_regressed"] != (record["stable_match"] and not record["candidate_match"]):
        raise GoldenRegressionError(f"{label}.candidate_regressed is inconsistent")


def validate_golden_regression_report(report: dict[str, Any]) -> None:
    require_exact_fields(report, REPORT_FIELDS, "report")
    if report["schema_version"] != 1:
        raise GoldenRegressionError("report.schema_version must be 1")
    if report["report_kind"] != "golden_regression_report":
        raise GoldenRegressionError("report.report_kind must be golden_regression_report")
    for field in ("created_at", "manifest_path", "run_id", "domain", "base_model_id"):
        if not isinstance(report[field], str) or not report[field]:
            raise GoldenRegressionError(f"report.{field} must be a non-empty string")

    cases = report["cases"]
    if not isinstance(cases, list) or not cases:
        raise GoldenRegressionError("report.cases must be a non-empty array")
    for index, case in enumerate(cases):
        validate_case_record(case, f"report.cases[{index}]")

    total_cases = len(cases)
    validate_adapter_summary(report["candidate"], "report.candidate", total_cases)
    validate_adapter_summary(report["stable"], "report.stable", total_cases)
    if report["candidate"]["status"] != "candidate":
        raise GoldenRegressionError("report.candidate.status must be candidate")
    if report["stable"]["status"] != "stable":
        raise GoldenRegressionError("report.stable.status must be stable")

    eval_summary = require_object(report["eval"], "report.eval")
    require_exact_fields(eval_summary, EVAL_FIELDS, "report.eval")
    for field in ("eval_name", "metric", "golden_set", "decision"):
        if not isinstance(eval_summary[field], str) or not eval_summary[field]:
            raise GoldenRegressionError(f"report.eval.{field} must be a non-empty string")
    for field in ("threshold", "candidate_score", "stable_score"):
        validate_score(eval_summary[field], f"report.eval.{field}")
    if not isinstance(eval_summary["score_delta"], (int, float)) or isinstance(
        eval_summary["score_delta"],
        bool,
    ):
        raise GoldenRegressionError("report.eval.score_delta must be numeric")
    for field in ("passed", "promotion_blocked"):
        if not isinstance(eval_summary[field], bool):
            raise GoldenRegressionError(f"report.eval.{field} must be boolean")
    if eval_summary["candidate_score"] != report["candidate"]["score"]:
        raise GoldenRegressionError("report.eval.candidate_score differs from candidate score")
    if eval_summary["stable_score"] != report["stable"]["score"]:
        raise GoldenRegressionError("report.eval.stable_score differs from stable score")
    if eval_summary["score_delta"] != round(
        eval_summary["candidate_score"] - eval_summary["stable_score"],
        6,
    ):
        raise GoldenRegressionError("report.eval.score_delta is inconsistent")
    if eval_summary["promotion_blocked"] == eval_summary["passed"]:
        raise GoldenRegressionError("report.eval promotion_blocked must be inverse of passed")
    if eval_summary["decision"] not in {"promote_allowed", "blocked"}:
        raise GoldenRegressionError("report.eval.decision is unsupported")
    if (eval_summary["decision"] == "blocked") != eval_summary["promotion_blocked"]:
        raise GoldenRegressionError("report.eval.decision is inconsistent")
    block_reasons = eval_summary["block_reasons"]
    if not isinstance(block_reasons, list):
        raise GoldenRegressionError("report.eval.block_reasons must be an array")
    if eval_summary["promotion_blocked"] and not block_reasons:
        raise GoldenRegressionError("blocked report must include block_reasons")
    if not eval_summary["promotion_blocked"] and block_reasons:
        raise GoldenRegressionError("passing report must not include block_reasons")
    for index, reason in enumerate(block_reasons):
        if not isinstance(reason, str) or not reason:
            raise GoldenRegressionError(f"report.eval.block_reasons[{index}] must be non-empty")


def golden_regression_report_json(report: dict[str, Any]) -> str:
    validate_golden_regression_report(report)
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def write_golden_regression_report(report: dict[str, Any], path: str | Path) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(golden_regression_report_json(report), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="candidate_manifest.json")
    parser.add_argument("--candidate-adpt", required=True, type=Path)
    parser.add_argument("--stable-adpt", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--candidate-output", choices=OUTPUT_BEHAVIORS, default="exact")
    parser.add_argument("--stable-output", choices=OUTPUT_BEHAVIORS, default="exact")
    parser.add_argument("--created-at", default="2026-07-08T00:00:00Z")
    parser.add_argument(
        "--allow-blocked",
        action="store_true",
        help="Write/print blocked reports and still exit 0.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = build_golden_regression_report(
        args.manifest,
        candidate_adpt=args.candidate_adpt,
        stable_adpt=args.stable_adpt,
        candidate_behavior=args.candidate_output,
        stable_behavior=args.stable_output,
        created_at=args.created_at,
    )
    if args.output is None:
        print(golden_regression_report_json(report), end="")
    else:
        write_golden_regression_report(report, args.output)

    if report["eval"]["promotion_blocked"] and not args.allow_blocked:
        reasons = ",".join(report["eval"]["block_reasons"])
        print(f"golden regression blocked promotion: {reasons}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        GoldenRegressionError,
        OSError,
        ValueError,
        adpt_v1.ADPTParseError,
        candidate_to_adpt.CandidateConversionError,
    ) as exc:
        print(f"golden regression failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
