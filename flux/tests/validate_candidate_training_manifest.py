#!/usr/bin/env python3
"""Validate candidate training manifest schema and fixtures."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs" / "candidate_manifest.schema.json"
DOC = ROOT / "docs" / "candidate-training-contract.md"
FIXTURE_ROOT = ROOT / "flux" / "tests" / "fixtures" / "training_pipeline"
DATASET_ROOT = FIXTURE_ROOT / "dataset_layout"
NEGATIVE = FIXTURE_ROOT / "candidate_contract" / "missing_dataset_hash.json"
DOMAINS = ("security", "code")
RUN_DATE = "2026-07-08"
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

REQUIRED_FIELDS = (
    "schema_version",
    "manifest_kind",
    "candidate_id",
    "run_id",
    "status",
    "created_at",
    "domain",
    "base_model_id",
    "dataset_hash",
    "dataset",
    "rank",
    "dtype",
    "train_config",
    "eval_config",
    "output_artifact",
)

DATASET_FIELDS = (
    "raw_dataset",
    "raw_dataset_sha256",
    "golden_set",
    "golden_set_sha256",
    "example_count",
    "golden_case_count",
)

OUTPUT_FIELDS = (
    "kind",
    "path",
    "expected_adpt_path",
)

DTYPES = {"f16", "bf16", "f32", "q4_0", "q5_0", "q8_0"}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def load_jsonl_count(path: Path) -> int:
    count = 0
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            value = json.loads(line)
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            count += 1
    if count <= 0:
        raise AssertionError(f"{path} must contain at least one JSONL row")
    return count


def canonical_dataset_hash(domain: str, dataset: dict[str, Any]) -> str:
    descriptor = {"domain": domain}
    for field in DATASET_FIELDS:
        descriptor[field] = dataset[field]
    payload = json.dumps(descriptor, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def require_exact_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing field: {missing[0]}")
    extra = sorted(set(value) - set(fields))
    if extra:
        raise AssertionError(f"{label} unexpected field: {extra[0]}")


def require_non_empty_string(value: dict[str, Any], field: str, label: str) -> str:
    raw = value.get(field)
    if not isinstance(raw, str) or not raw:
        raise AssertionError(f"{label} field {field} must be a non-empty string")
    return raw


def require_sha256(value: dict[str, Any], field: str, label: str) -> str:
    raw = require_non_empty_string(value, field, label)
    if not SHA256_RE.fullmatch(raw):
        raise AssertionError(f"{label} field {field} must be sha256:<64 lowercase hex>")
    return raw


def validate_doc_and_schema() -> None:
    schema = load_json(SCHEMA_PATH)
    required = schema.get("required")
    if required != list(REQUIRED_FIELDS):
        raise AssertionError(f"candidate manifest schema required fields mismatch: {required}")
    properties = schema.get("properties", {})
    missing_properties = set(REQUIRED_FIELDS) - set(properties)
    if missing_properties:
        raise AssertionError(f"candidate manifest schema missing properties: {sorted(missing_properties)}")
    if schema.get("additionalProperties") is not False:
        raise AssertionError("candidate manifest schema must reject top-level additional properties")

    text = DOC.read_text(encoding="utf-8")
    required_terms = (
        "candidate_manifest.json",
        "base_model_id",
        "dataset_hash",
        "rank",
        "dtype",
        "train_config",
        "eval_config",
        "docs/candidate_manifest.schema.json",
    )
    missing_terms = [term for term in required_terms if term not in text]
    if missing_terms:
        raise AssertionError(f"candidate training contract doc missing terms: {missing_terms}")


def validate_manifest(path: Path, *, domain: str, run_config: dict[str, Any]) -> None:
    manifest = load_json(path)
    if not isinstance(manifest, dict):
        raise AssertionError(f"{path} must contain a JSON object")

    require_exact_fields(manifest, REQUIRED_FIELDS, str(path))
    if manifest["schema_version"] != 1:
        raise AssertionError(f"{path} schema_version must be 1")
    if manifest["manifest_kind"] != "candidate_training_manifest":
        raise AssertionError(f"{path} manifest_kind mismatch")
    if manifest["status"] != "candidate":
        raise AssertionError(f"{path} status must be candidate")
    if manifest["domain"] != domain:
        raise AssertionError(f"{path} domain mismatch: {manifest['domain']}")
    if manifest["run_id"] != f"{RUN_DATE}/{domain}":
        raise AssertionError(f"{path} run_id mismatch: {manifest['run_id']}")
    if manifest["base_model_id"] != run_config["base_model_id"]:
        raise AssertionError(f"{path} base_model_id must match run_config.json")
    require_non_empty_string(manifest, "candidate_id", str(path))
    require_sha256(manifest, "dataset_hash", str(path))

    try:
        datetime.fromisoformat(manifest["created_at"].replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise AssertionError(f"{path} created_at must be an ISO date-time") from exc

    rank = manifest["rank"]
    if not isinstance(rank, int) or rank <= 0:
        raise AssertionError(f"{path} rank must be a positive integer")
    if manifest["dtype"] not in DTYPES:
        raise AssertionError(f"{path} dtype is unsupported: {manifest['dtype']}")
    if not isinstance(manifest["train_config"], dict) or not manifest["train_config"]:
        raise AssertionError(f"{path} train_config must be a non-empty object")
    if not isinstance(manifest["eval_config"], dict) or not manifest["eval_config"]:
        raise AssertionError(f"{path} eval_config must be a non-empty object")

    dataset = manifest["dataset"]
    if not isinstance(dataset, dict):
        raise AssertionError(f"{path} dataset must be an object")
    require_exact_fields(dataset, DATASET_FIELDS, f"{path} dataset")
    raw_dataset = require_non_empty_string(dataset, "raw_dataset", f"{path} dataset")
    golden_set = require_non_empty_string(dataset, "golden_set", f"{path} dataset")
    raw_sha = require_sha256(dataset, "raw_dataset_sha256", f"{path} dataset")
    golden_sha = require_sha256(dataset, "golden_set_sha256", f"{path} dataset")

    if raw_dataset != run_config["raw_dataset"]:
        raise AssertionError(f"{path} raw_dataset must match run_config.json")
    if golden_set != run_config["golden_set"]:
        raise AssertionError(f"{path} golden_set must match run_config.json")

    run_dir = path.parent
    raw_path = (run_dir / raw_dataset).resolve()
    golden_path = (run_dir / golden_set).resolve()
    if raw_sha != sha256_file(raw_path):
        raise AssertionError(f"{path} raw_dataset_sha256 mismatch")
    if golden_sha != sha256_file(golden_path):
        raise AssertionError(f"{path} golden_set_sha256 mismatch")
    if dataset["example_count"] != load_jsonl_count(raw_path):
        raise AssertionError(f"{path} example_count mismatch")
    if dataset["golden_case_count"] != load_jsonl_count(golden_path):
        raise AssertionError(f"{path} golden_case_count mismatch")
    if manifest["dataset_hash"] != canonical_dataset_hash(domain, dataset):
        raise AssertionError(f"{path} dataset_hash mismatch")

    output_artifact = manifest["output_artifact"]
    if not isinstance(output_artifact, dict):
        raise AssertionError(f"{path} output_artifact must be an object")
    require_exact_fields(output_artifact, OUTPUT_FIELDS, f"{path} output_artifact")
    for field in OUTPUT_FIELDS:
        require_non_empty_string(output_artifact, field, f"{path} output_artifact")


def validate_domain_manifest(domain: str) -> None:
    run_dir = DATASET_ROOT / "runs" / RUN_DATE / domain
    run_config_path = run_dir / "run_config.json"
    manifest_path = run_dir / "candidate_manifest.json"
    if not run_config_path.is_file():
        raise AssertionError(f"run_config missing: {run_config_path}")
    if not manifest_path.is_file():
        raise AssertionError(f"candidate manifest missing: {manifest_path}")
    run_config = load_json(run_config_path)
    validate_manifest(manifest_path, domain=domain, run_config=run_config)


def validate_negative_fixture() -> None:
    manifest = load_json(NEGATIVE)
    if not isinstance(manifest, dict):
        raise AssertionError(f"{NEGATIVE} must contain a JSON object")
    try:
        require_exact_fields(manifest, REQUIRED_FIELDS, str(NEGATIVE))
    except AssertionError as exc:
        if "missing field: dataset_hash" not in str(exc):
            raise
    else:
        raise AssertionError("missing dataset_hash negative fixture should fail")


def main() -> int:
    validate_doc_and_schema()
    for domain in DOMAINS:
        validate_domain_manifest(domain)
    validate_negative_fixture()
    print("candidate training manifest validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"candidate training manifest validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
