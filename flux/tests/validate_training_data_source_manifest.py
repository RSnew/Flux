#!/usr/bin/env python3
"""Validate local training data source provenance and license gate fixtures."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "training-data-source-policy.md"
SCHEMA = ROOT / "docs" / "training-data-source-manifest.schema.json"
MANIFEST = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "training_pipeline"
    / "source_manifest"
    / "local_source_manifest.json"
)
INVALID_UNKNOWN = MANIFEST.with_name("invalid_trainable_unknown_license.json")
DATASET_ROOT = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "training_pipeline"
    / "dataset_layout"
)

REQUIRED_TOP_LEVEL = {
    "schema_version",
    "manifest_kind",
    "created_at",
    "policy_doc",
    "schema_doc",
    "scope",
    "sources",
}
REQUIRED_SOURCE_FIELDS = {
    "source_id",
    "name",
    "category",
    "artifact_type",
    "location",
    "trainable",
    "license",
    "permission_status",
    "allowed_uses",
    "permission_evidence",
}
REQUIRED_CATEGORIES = {
    "smoke_training_fixture",
    "golden_regression_fixture",
    "runtime_only_model_fixture",
    "runtime_only_adapter_fixture",
    "historical_experiment_artifact",
}
TRAINING_USES = {"train_smoke", "training", "fine_tuning", "production_training"}
UNKNOWN_MARKERS = ("unknown", "unknown-license", "model-card-unknown")
RUNTIME_ONLY_SOURCE_IDS = {
    "runtime-tinyllama-base-gguf",
    "runtime-tinyllama-law-lora-gguf",
    "runtime-law-tinyllama-adpt-bridge",
}
HISTORICAL_SOURCE_ID = "historical-flux-code-candidate-v1-mlx-lora-artifacts"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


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


def resolve_path(path_text: str) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        return path
    return ROOT / path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_string(value: Any, context: str) -> str:
    if not isinstance(value, str) or not value:
        raise AssertionError(f"{context} must be a non-empty string")
    return value


def validate_docs() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "smoke_training_fixture",
        "golden_regression_fixture",
        "runtime_only_model_fixture",
        "historical_experiment_artifact",
        "model-card-unknown",
        "trainable=false",
    )
    missing_terms = [term for term in required_doc_terms if term not in doc_text]
    if missing_terms:
        raise AssertionError(f"{DOC} missing policy terms: {missing_terms}")

    schema = load_json(SCHEMA)
    if schema.get("title") != "2T Training Data Source Manifest":
        raise AssertionError(f"{SCHEMA} has unexpected title")
    schema_text = json.dumps(schema, sort_keys=True)
    for category in REQUIRED_CATEGORIES:
        if category not in schema_text:
            raise AssertionError(f"{SCHEMA} missing category {category}")


def validate_location(source: dict[str, Any]) -> Path:
    source_id = require_string(source.get("source_id"), "source_id")
    location = source.get("location")
    if not isinstance(location, dict):
        raise AssertionError(f"{source_id} location must be an object")
    kind = require_string(location.get("kind"), f"{source_id} location.kind")
    path_text = require_string(location.get("path"), f"{source_id} location.path")
    path = resolve_path(path_text)

    if "/System/Volumes/Data" in str(path):
        raise AssertionError(f"{source_id} must not point model/data fixtures at the system disk")
    if kind == "directory":
        if not path.is_dir():
            raise AssertionError(f"{source_id} directory does not exist: {path}")
    else:
        if not path.is_file():
            raise AssertionError(f"{source_id} file does not exist: {path}")

    expected_bytes = location.get("bytes")
    if expected_bytes is not None:
        if not isinstance(expected_bytes, int) or expected_bytes < 0:
            raise AssertionError(f"{source_id} location.bytes must be a non-negative integer")
        actual_bytes = path.stat().st_size
        if actual_bytes != expected_bytes:
            raise AssertionError(
                f"{source_id} byte size mismatch: expected {expected_bytes}, got {actual_bytes}"
            )

    expected_sha = location.get("sha256")
    if expected_sha is not None:
        if not isinstance(expected_sha, str) or len(expected_sha) != 64:
            raise AssertionError(f"{source_id} location.sha256 must be 64 lowercase hex chars")
        int(expected_sha, 16)
        if not location.get("external"):
            actual_sha = sha256_file(path)
            if actual_sha != expected_sha:
                raise AssertionError(
                    f"{source_id} sha256 mismatch: expected {expected_sha}, got {actual_sha}"
                )
        else:
            require_string(location.get("hash_verified_by"), f"{source_id} hash_verified_by")

    if kind == "jsonl_row":
        require_string(location.get("jsonl_field"), f"{source_id} location.jsonl_field")
        require_string(location.get("jsonl_value"), f"{source_id} location.jsonl_value")

    return path


def has_unknown_marker(source: dict[str, Any]) -> bool:
    combined = f"{source.get('license', '')} {source.get('permission_status', '')}".lower()
    return any(marker in combined for marker in UNKNOWN_MARKERS)


def validate_source(source: dict[str, Any]) -> Path:
    missing = sorted(REQUIRED_SOURCE_FIELDS - set(source))
    if missing:
        raise AssertionError(f"source missing required field {missing[0]}: {source}")
    source_id = require_string(source["source_id"], "source_id")
    require_string(source["name"], f"{source_id} name")
    category = require_string(source["category"], f"{source_id} category")
    if category not in REQUIRED_CATEGORIES:
        raise AssertionError(f"{source_id} has invalid category {category}")
    require_string(source["artifact_type"], f"{source_id} artifact_type")
    if not isinstance(source["trainable"], bool):
        raise AssertionError(f"{source_id} trainable must be boolean")
    require_string(source["license"], f"{source_id} license")
    require_string(source["permission_status"], f"{source_id} permission_status")
    require_string(source["permission_evidence"], f"{source_id} permission_evidence")
    allowed_uses = source["allowed_uses"]
    if not isinstance(allowed_uses, list) or not allowed_uses:
        raise AssertionError(f"{source_id} allowed_uses must be a non-empty array")
    if any(not isinstance(use, str) or not use for use in allowed_uses):
        raise AssertionError(f"{source_id} allowed_uses must contain non-empty strings")

    path = validate_location(source)
    if source["trainable"]:
        if category != "smoke_training_fixture":
            raise AssertionError(f"{source_id} trainable sources must be smoke_training_fixture")
        missing_training_uses = sorted({"train_smoke", "training"} - set(allowed_uses))
        if missing_training_uses:
            raise AssertionError(
                f"{source_id} trainable sources missing training uses: {missing_training_uses}"
            )
        if has_unknown_marker(source):
            raise AssertionError(f"{source_id} trainable source has unknown license or permission")
    elif has_unknown_marker(source):
        training_overlap = sorted(TRAINING_USES.intersection(allowed_uses))
        if training_overlap:
            raise AssertionError(
                f"{source_id} unknown-license source lists training uses: {training_overlap}"
            )

    if category in {"runtime_only_model_fixture", "runtime_only_adapter_fixture"}:
        if source["trainable"]:
            raise AssertionError(f"{source_id} runtime-only fixture cannot be trainable")
        if "runtime_smoke" not in allowed_uses and "parser_fixture" not in allowed_uses:
            raise AssertionError(f"{source_id} runtime fixture lacks a runtime/parser allowed use")

    if category == "historical_experiment_artifact":
        if source["trainable"]:
            raise AssertionError(f"{source_id} historical artifacts cannot be trainable")
        if allowed_uses != ["inventory_only"]:
            raise AssertionError(f"{source_id} historical artifacts must be inventory_only")

    return path


def validate_manifest_payload(
    manifest: dict[str, Any], *, require_current_inventory: bool
) -> dict[str, dict[str, Any]]:
    missing = sorted(REQUIRED_TOP_LEVEL - set(manifest))
    if missing:
        raise AssertionError(f"manifest missing required field {missing[0]}")
    if manifest["schema_version"] != 1:
        raise AssertionError("manifest schema_version must be 1")
    if manifest["manifest_kind"] != "training_data_source_manifest":
        raise AssertionError("manifest_kind must be training_data_source_manifest")
    if manifest["policy_doc"] != "docs/training-data-source-policy.md":
        raise AssertionError("manifest policy_doc must point at training-data-source-policy.md")
    if manifest["schema_doc"] != "docs/training-data-source-manifest.schema.json":
        raise AssertionError("manifest schema_doc must point at source manifest schema")

    scope = manifest["scope"]
    if not isinstance(scope, dict):
        raise AssertionError("manifest scope must be an object")
    for field in ("repo_fixture_root", "external_model_fixture_root", "historical_lora_root"):
        path = resolve_path(require_string(scope.get(field), f"scope.{field}"))
        if not path.exists():
            raise AssertionError(f"scope path does not exist: {field}={path}")

    sources = manifest["sources"]
    if not isinstance(sources, list) or not sources:
        raise AssertionError("manifest sources must be a non-empty array")

    source_by_id: dict[str, dict[str, Any]] = {}
    category_counts: dict[str, int] = {}
    for source in sources:
        if not isinstance(source, dict):
            raise AssertionError("each source must be an object")
        source_id = require_string(source.get("source_id"), "source_id")
        if source_id in source_by_id:
            raise AssertionError(f"duplicate source_id: {source_id}")
        validate_source(source)
        source_by_id[source_id] = source
        category = str(source["category"])
        category_counts[category] = category_counts.get(category, 0) + 1

    if require_current_inventory:
        missing_categories = sorted(REQUIRED_CATEGORIES - set(category_counts))
        if missing_categories:
            raise AssertionError(f"manifest missing categories: {missing_categories}")

    return source_by_id


def validate_raw_training_rows(source_by_id: dict[str, dict[str, Any]]) -> None:
    raw_files = sorted((DATASET_ROOT / "data" / "domains").glob("*/raw/*.jsonl"))
    if not raw_files:
        raise AssertionError("no raw training JSONL fixtures found")
    for path in raw_files:
        for row in load_jsonl(path):
            source_id = require_string(row.get("source_id"), f"{path} row.source_id")
            source = source_by_id.get(source_id)
            if source is None:
                raise AssertionError(f"{path} row references unknown source_id {source_id}")
            if not source["trainable"]:
                raise AssertionError(f"{path} source_id {source_id} is not trainable")
            if source["category"] != "smoke_training_fixture":
                raise AssertionError(f"{path} source_id {source_id} is not a smoke fixture")
            location = source["location"]
            if resolve_path(str(location["path"])).resolve() != path.resolve():
                raise AssertionError(f"{source_id} manifest path does not match raw fixture {path}")
            if location.get("jsonl_field") != "source_id" or location.get("jsonl_value") != source_id:
                raise AssertionError(f"{source_id} manifest JSONL row binding is incorrect")


def validate_golden_rows(source_by_id: dict[str, dict[str, Any]]) -> None:
    golden_files = sorted((DATASET_ROOT / "golden").glob("*/*.jsonl"))
    if not golden_files:
        raise AssertionError("no golden JSONL fixtures found")
    for path in golden_files:
        for row in load_jsonl(path):
            case_id = require_string(row.get("case_id"), f"{path} row.case_id")
            source = source_by_id.get(case_id)
            if source is None:
                raise AssertionError(f"{path} row references unknown golden case source {case_id}")
            if source["trainable"]:
                raise AssertionError(f"{path} golden case {case_id} must not be trainable")
            if source["category"] != "golden_regression_fixture":
                raise AssertionError(f"{path} golden case {case_id} has wrong source category")
            if "golden_regression" not in source["allowed_uses"]:
                raise AssertionError(f"{path} golden case {case_id} lacks golden_regression use")
            location = source["location"]
            if resolve_path(str(location["path"])).resolve() != path.resolve():
                raise AssertionError(f"{case_id} manifest path does not match golden fixture {path}")
            if location.get("jsonl_field") != "case_id" or location.get("jsonl_value") != case_id:
                raise AssertionError(f"{case_id} manifest JSONL row binding is incorrect")


def validate_runtime_only_fixtures(source_by_id: dict[str, dict[str, Any]]) -> None:
    for source_id in sorted(RUNTIME_ONLY_SOURCE_IDS):
        source = source_by_id.get(source_id)
        if source is None:
            raise AssertionError(f"runtime source missing: {source_id}")
        if source["trainable"]:
            raise AssertionError(f"{source_id} must remain runtime-only")
        if source_id.startswith("runtime-tinyllama") and not has_unknown_marker(source):
            raise AssertionError(f"{source_id} must record model-card-unknown status")
        if "train_smoke" in source["allowed_uses"]:
            raise AssertionError(f"{source_id} must not allow train_smoke")


def validate_historical_inventory(source_by_id: dict[str, dict[str, Any]]) -> None:
    source = source_by_id.get(HISTORICAL_SOURCE_ID)
    if source is None:
        raise AssertionError(f"historical source missing: {HISTORICAL_SOURCE_ID}")
    location = source["location"]
    root = resolve_path(str(location["path"]))
    safetensors = sorted(root.rglob("*adapters.safetensors"))
    adapter_configs = sorted(root.rglob("adapter_config.json"))
    if len(safetensors) != location.get("observed_safetensors_count"):
        raise AssertionError(
            f"historical safetensors count mismatch: expected "
            f"{location.get('observed_safetensors_count')}, got {len(safetensors)}"
        )
    if len(adapter_configs) != location.get("observed_adapter_config_count"):
        raise AssertionError(
            f"historical adapter_config count mismatch: expected "
            f"{location.get('observed_adapter_config_count')}, got {len(adapter_configs)}"
        )
    inventory_doc = resolve_path(str(location.get("inventory_doc", "")))
    if not inventory_doc.is_file():
        raise AssertionError(f"historical inventory_doc missing: {inventory_doc}")
    inventory_text = inventory_doc.read_text(encoding="utf-8")
    if "Local LoRA-style safetensors" not in inventory_text:
        raise AssertionError("historical inventory doc missing LoRA safetensors marker")


def validate_negative_fixture() -> None:
    invalid = load_json(INVALID_UNKNOWN)
    try:
        validate_manifest_payload(invalid, require_current_inventory=False)
    except AssertionError as exc:
        if "unknown" not in str(exc):
            raise AssertionError(f"negative fixture failed for wrong reason: {exc}") from exc
        return
    raise AssertionError("negative trainable unknown-license fixture unexpectedly passed")


def main() -> int:
    validate_docs()
    manifest = load_json(MANIFEST)
    source_by_id = validate_manifest_payload(manifest, require_current_inventory=True)
    validate_raw_training_rows(source_by_id)
    validate_golden_rows(source_by_id)
    validate_runtime_only_fixtures(source_by_id)
    validate_historical_inventory(source_by_id)
    validate_negative_fixture()
    print("training data source manifest validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"training data source manifest validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
