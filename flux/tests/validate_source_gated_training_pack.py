#!/usr/bin/env python3
"""Validate the source-gated tiny training/eval pack fixture."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from validate_training_data_source_manifest import (
    validate_manifest_payload,
)


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "source-gated-training-pack.md"
SCHEMA = ROOT / "docs" / "source-gated-training-pack.schema.json"
SOURCE_MANIFEST = (
    ROOT
    / "flux"
    / "tests"
    / "fixtures"
    / "training_pipeline"
    / "source_manifest"
    / "local_source_manifest.json"
)
PACK_DIR = (
    ROOT / "flux" / "tests" / "fixtures" / "training_pipeline" / "source_gated_pack"
)
PACK_MANIFEST = PACK_DIR / "tiny_2t_smoke_pack.v1.json"

SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
UNKNOWN_MARKERS = ("unknown", "unknown-license", "model-card-unknown")
TRAINING_ALLOWED_USES = {"train_smoke", "training"}
TOP_LEVEL_FIELDS = (
    "schema_version",
    "manifest_kind",
    "pack_id",
    "version",
    "date",
    "created_at",
    "policy_doc",
    "schema_doc",
    "domains",
    "source_manifest_ref",
    "downstream_intended_use",
    "limits",
    "train",
    "eval",
)
SPLIT_FIELDS = ("path", "row_count", "byte_count", "sha256", "rows")
ROW_FIELDS = (
    "row_id",
    "source_id",
    "domain",
    "source_path",
    "source_row_field",
    "source_row_value",
    "source_row_hash",
    "source_row_bytes",
    "pack_row_hash",
    "pack_row_bytes",
)
LOCAL_MAX_TOTAL_PACK_BYTES = 16 * 1024


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise AssertionError(f"{path} must contain a JSON object")
    return value


def load_jsonl_lines(path: Path) -> list[tuple[str, dict[str, Any]]]:
    rows: list[tuple[str, dict[str, Any]]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.rstrip("\n")
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AssertionError(f"{path}:{line_number} is not valid JSONL: {exc}") from exc
            if not isinstance(value, dict):
                raise AssertionError(f"{path}:{line_number} must be a JSON object")
            rows.append((line, value))
    if not rows:
        raise AssertionError(f"{path} must contain at least one JSONL row")
    return rows


def resolve_path(path_text: str) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        return path
    return ROOT / path


def sha256_bytes(payload: bytes) -> str:
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def require_exact_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    missing = [field for field in fields if field not in value]
    if missing:
        raise AssertionError(f"{label} missing field: {missing[0]}")
    extra = sorted(set(value) - set(fields))
    if extra:
        raise AssertionError(f"{label} unexpected field: {extra[0]}")


def require_string(value: dict[str, Any], field: str, label: str) -> str:
    raw = value.get(field)
    if not isinstance(raw, str) or not raw:
        raise AssertionError(f"{label} {field} must be a non-empty string")
    return raw


def require_int(value: dict[str, Any], field: str, label: str) -> int:
    raw = value.get(field)
    if not isinstance(raw, int) or raw <= 0:
        raise AssertionError(f"{label} {field} must be a positive integer")
    return raw


def require_sha(value: dict[str, Any], field: str, label: str) -> str:
    raw = require_string(value, field, label)
    if not SHA256_RE.fullmatch(raw):
        raise AssertionError(f"{label} {field} must be sha256:<64 lowercase hex>")
    return raw


def has_unknown_marker(source: dict[str, Any]) -> bool:
    combined = f"{source.get('license', '')} {source.get('permission_status', '')}".lower()
    return any(marker in combined for marker in UNKNOWN_MARKERS)


def validate_doc_and_schema() -> None:
    doc_text = DOC.read_text(encoding="utf-8")
    required_doc_terms = (
        "13.2 Source-Gated Tiny Training Pack",
        "train_smoke",
        "training",
        "Golden rows",
        "runtime-only model fixtures",
        "historical inventory-only artifacts",
        "stale source row hashes",
        "hard local fixture limit",
    )
    missing = [term for term in required_doc_terms if term not in doc_text]
    if missing:
        raise AssertionError(f"{DOC} missing terms: {missing}")

    schema = load_json(SCHEMA)
    if schema.get("title") != "2T Source-Gated Tiny Training Pack":
        raise AssertionError(f"{SCHEMA} has unexpected title")
    if schema.get("additionalProperties") is not False:
        raise AssertionError(f"{SCHEMA} must reject top-level additional properties")
    schema_text = json.dumps(schema, sort_keys=True)
    for term in ("source_manifest_ref", "downstream_intended_use", "source_row_hash"):
        if term not in schema_text:
            raise AssertionError(f"{SCHEMA} missing term {term}")


def validate_source_manifest_ref(pack: dict[str, Any]) -> None:
    ref = pack.get("source_manifest_ref")
    if not isinstance(ref, dict):
        raise AssertionError("source_manifest_ref must be an object")
    require_exact_fields(ref, ("path", "sha256"), "source_manifest_ref")
    ref_path = resolve_path(require_string(ref, "path", "source_manifest_ref"))
    if ref_path.resolve() != SOURCE_MANIFEST.resolve():
        raise AssertionError(f"source_manifest_ref path mismatch: {ref_path}")
    if require_sha(ref, "sha256", "source_manifest_ref") != sha256_file(ref_path):
        raise AssertionError("source_manifest_ref sha256 is stale")


def validate_top_level(pack: dict[str, Any]) -> None:
    require_exact_fields(pack, TOP_LEVEL_FIELDS, str(PACK_MANIFEST))
    if pack["schema_version"] != 1:
        raise AssertionError("pack schema_version must be 1")
    if pack["manifest_kind"] != "source_gated_tiny_training_pack":
        raise AssertionError("pack manifest_kind mismatch")
    if pack["policy_doc"] != "docs/source-gated-training-pack.md":
        raise AssertionError("pack policy_doc mismatch")
    if pack["schema_doc"] != "docs/source-gated-training-pack.schema.json":
        raise AssertionError("pack schema_doc mismatch")
    if pack["domains"] != ["code", "security"]:
        raise AssertionError(f"pack domains must be deterministic: {pack['domains']}")
    intended_use = pack["downstream_intended_use"]
    if not isinstance(intended_use, list):
        raise AssertionError("downstream_intended_use must be an array")
    missing_uses = sorted({"training", "train_smoke"} - set(intended_use))
    if missing_uses:
        raise AssertionError(f"downstream_intended_use missing uses: {missing_uses}")
    limits = pack["limits"]
    if not isinstance(limits, dict):
        raise AssertionError("limits must be an object")
    require_exact_fields(limits, ("max_train_rows", "max_eval_rows", "max_total_pack_bytes"), "limits")
    for field in ("max_train_rows", "max_eval_rows", "max_total_pack_bytes"):
        require_int(limits, field, "limits")
    if limits["max_total_pack_bytes"] > LOCAL_MAX_TOTAL_PACK_BYTES:
        raise AssertionError("local test pack limit is too large")
    validate_source_manifest_ref(pack)


def find_source_row(entry: dict[str, Any], source: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    source_path = resolve_path(require_string(entry, "source_path", "pack row"))
    location = source["location"]
    expected_path = resolve_path(str(location["path"]))
    if source_path.resolve() != expected_path.resolve():
        raise AssertionError(f"{entry['row_id']} source_path does not match source manifest")

    field = require_string(entry, "source_row_field", "pack row")
    value = require_string(entry, "source_row_value", "pack row")
    if location.get("jsonl_field") != field or location.get("jsonl_value") != value:
        raise AssertionError(f"{entry['row_id']} source row binding does not match source manifest")

    for line, row in load_jsonl_lines(source_path):
        if row.get(field) == value:
            return line, row
    raise AssertionError(f"{entry['row_id']} source row not found in {source_path}")


def validate_entry_source_gate(
    split_name: str,
    entry: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    source_id = require_string(entry, "source_id", f"{split_name} row")
    source = source_by_id.get(source_id)
    if source is None:
        raise AssertionError(f"{split_name} row references unknown source_id {source_id}")
    category = source["category"]
    if category in {"runtime_only_model_fixture", "runtime_only_adapter_fixture"}:
        raise AssertionError(f"{source_id} runtime-only source cannot be used in tiny pack")
    if category == "historical_experiment_artifact":
        raise AssertionError(f"{source_id} historical inventory-only artifact cannot be used in tiny pack")
    if has_unknown_marker(source):
        raise AssertionError(f"{source_id} has unknown license or permission")

    if split_name == "train":
        if category == "golden_regression_fixture":
            raise AssertionError(f"{source_id} golden rows are eval-only")
        if category != "smoke_training_fixture":
            raise AssertionError(f"{source_id} train row must be smoke_training_fixture")
        if not source["trainable"]:
            raise AssertionError(f"{source_id} train row source is not trainable")
        missing_uses = sorted(TRAINING_ALLOWED_USES - set(source["allowed_uses"]))
        if missing_uses:
            raise AssertionError(f"{source_id} source missing training allowed uses: {missing_uses}")
    else:
        if category != "golden_regression_fixture":
            raise AssertionError(f"{source_id} eval row must be golden_regression_fixture")
        if source["trainable"]:
            raise AssertionError(f"{source_id} eval source must not be trainable")
        if "golden_regression" not in source["allowed_uses"]:
            raise AssertionError(f"{source_id} eval source lacks golden_regression use")
    return source


def validate_materialized_row(
    split_name: str,
    entry: dict[str, Any],
    source_row: dict[str, Any],
    pack_line: str,
    pack_row: dict[str, Any],
) -> None:
    domain = require_string(entry, "domain", f"{split_name} row")
    row_id = require_string(entry, "row_id", f"{split_name} row")
    source_id = require_string(entry, "source_id", f"{split_name} row")

    pack_payload = pack_line.encode("utf-8")
    if len(pack_payload) != entry["pack_row_bytes"]:
        raise AssertionError(f"{row_id} materialized pack row byte count mismatch")
    if sha256_bytes(pack_payload) != entry["pack_row_hash"]:
        raise AssertionError(f"{row_id} materialized pack row hash mismatch")

    if pack_row.get("source_id") != source_id:
        raise AssertionError(f"{row_id} materialized row source_id mismatch")
    if pack_row.get("domain") != domain:
        raise AssertionError(f"{row_id} materialized row domain mismatch")

    if split_name == "train":
        expected_fields = {"domain", "prompt", "response", "source_id"}
        if set(pack_row) != expected_fields:
            raise AssertionError(f"{row_id} train pack row fields mismatch")
        for field in ("prompt", "response"):
            if pack_row[field] != source_row.get(field):
                raise AssertionError(f"{row_id} train pack row {field} differs from source")
    else:
        expected_fields = {"case_id", "domain", "expected", "input", "source_id"}
        if set(pack_row) != expected_fields:
            raise AssertionError(f"{row_id} eval pack row fields mismatch")
        if pack_row["case_id"] != row_id:
            raise AssertionError(f"{row_id} eval pack row case_id mismatch")
        for field in ("domain", "expected", "input"):
            if pack_row[field] != source_row.get(field):
                raise AssertionError(f"{row_id} eval pack row {field} differs from source")


def validate_split(
    pack: dict[str, Any],
    split_name: str,
    source_by_id: dict[str, dict[str, Any]],
    global_row_ids: set[str],
) -> int:
    split = pack[split_name]
    if not isinstance(split, dict):
        raise AssertionError(f"{split_name} must be an object")
    require_exact_fields(split, SPLIT_FIELDS, split_name)
    split_path = resolve_path(require_string(split, "path", split_name))
    if not split_path.is_file():
        raise AssertionError(f"{split_name} materialized JSONL missing: {split_path}")

    rows = split["rows"]
    if not isinstance(rows, list) or not rows:
        raise AssertionError(f"{split_name} rows must be a non-empty array")
    if split["row_count"] != len(rows):
        raise AssertionError(f"{split_name} row_count mismatch")
    limit_key = "max_train_rows" if split_name == "train" else "max_eval_rows"
    if len(rows) > pack["limits"][limit_key]:
        raise AssertionError(f"{split_name} row count exceeds tiny pack limit")

    payload = split_path.read_bytes()
    if require_int(split, "byte_count", split_name) != len(payload):
        raise AssertionError(f"{split_name} byte_count mismatch")
    if require_sha(split, "sha256", split_name) != sha256_bytes(payload):
        raise AssertionError(f"{split_name} sha256 mismatch")

    materialized_rows = load_jsonl_lines(split_path)
    if len(materialized_rows) != len(rows):
        raise AssertionError(f"{split_name} materialized row count mismatch")
    row_ids = [require_string(entry, "row_id", f"{split_name} row") for entry in rows]

    for entry, (pack_line, pack_row) in zip(rows, materialized_rows):
        if not isinstance(entry, dict):
            raise AssertionError(f"{split_name} row entry must be an object")
        require_exact_fields(entry, ROW_FIELDS, f"{split_name} row")
        row_id = require_string(entry, "row_id", f"{split_name} row")
        if row_id in global_row_ids:
            raise AssertionError(f"duplicate row id: {row_id}")
        global_row_ids.add(row_id)
        source_row_value = require_string(entry, "source_row_value", f"{split_name} row")
        require_sha(entry, "source_row_hash", f"{split_name} row")
        require_sha(entry, "pack_row_hash", f"{split_name} row")
        require_int(entry, "source_row_bytes", f"{split_name} row")
        require_int(entry, "pack_row_bytes", f"{split_name} row")

        source = validate_entry_source_gate(split_name, entry, source_by_id)
        if source_row_value != row_id:
            raise AssertionError(f"{row_id} row_id must match source row value")
        source_line, source_row = find_source_row(entry, source)
        source_payload = source_line.encode("utf-8")
        if len(source_payload) != entry["source_row_bytes"]:
            raise AssertionError(f"{row_id} source row byte count mismatch")
        if sha256_bytes(source_payload) != entry["source_row_hash"]:
            raise AssertionError(f"{row_id} source row hash mismatch")
        validate_materialized_row(split_name, entry, source_row, pack_line, pack_row)

    if row_ids != sorted(row_ids):
        raise AssertionError(f"{split_name} row entries must be sorted by row_id")

    return len(payload)


def validate_pack_payload(
    pack: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
) -> None:
    validate_top_level(pack)
    global_row_ids: set[str] = set()
    train_bytes = validate_split(pack, "train", source_by_id, global_row_ids)
    eval_bytes = validate_split(pack, "eval", source_by_id, global_row_ids)
    total_bytes = train_bytes + eval_bytes
    if total_bytes > pack["limits"]["max_total_pack_bytes"]:
        raise AssertionError("oversized local test pack")
    if total_bytes > LOCAL_MAX_TOTAL_PACK_BYTES:
        raise AssertionError("oversized local test pack exceeds hard local fixture limit")


def expect_invalid(
    label: str,
    pack: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
    expected: str,
    mutate_pack: Any | None = None,
    mutate_sources: Any | None = None,
) -> None:
    candidate_pack = copy.deepcopy(pack)
    candidate_sources = copy.deepcopy(source_by_id)
    if mutate_pack is not None:
        mutate_pack(candidate_pack)
    if mutate_sources is not None:
        mutate_sources(candidate_sources)
    try:
        validate_pack_payload(candidate_pack, candidate_sources)
    except AssertionError as exc:
        if expected not in str(exc):
            raise AssertionError(f"{label} failed for wrong reason: {exc}") from exc
        return
    raise AssertionError(f"{label} unexpectedly passed")


def validate_negative_cases(
    pack: dict[str, Any],
    source_by_id: dict[str, dict[str, Any]],
) -> None:
    expect_invalid(
        "runtime-only model source",
        pack,
        source_by_id,
        "runtime-only source",
        mutate_pack=lambda candidate: candidate["train"]["rows"][0].update(
            {"row_id": "runtime-tinyllama-base-gguf", "source_id": "runtime-tinyllama-base-gguf"}
        ),
    )
    expect_invalid(
        "historical inventory source",
        pack,
        source_by_id,
        "historical inventory-only",
        mutate_pack=lambda candidate: candidate["train"]["rows"][0].update(
            {
                "row_id": "historical-flux-code-candidate-v1-mlx-lora-artifacts",
                "source_id": "historical-flux-code-candidate-v1-mlx-lora-artifacts",
            }
        ),
    )
    expect_invalid(
        "unknown-license source",
        pack,
        source_by_id,
        "unknown license",
        mutate_sources=lambda candidate: candidate["code-smoke-001"].update(
            {"license": "unknown-license"}
        ),
    )
    expect_invalid(
        "golden row in train split",
        pack,
        source_by_id,
        "golden rows are eval-only",
        mutate_pack=lambda candidate: candidate["train"]["rows"][0].update(
            {"row_id": "code-golden-001", "source_id": "code-golden-001"}
        ),
    )
    expect_invalid(
        "duplicate row id",
        pack,
        source_by_id,
        "duplicate row id",
        mutate_pack=lambda candidate: candidate["train"]["rows"][1].update(
            {"row_id": candidate["train"]["rows"][0]["row_id"]}
        ),
    )
    expect_invalid(
        "missing source_id",
        pack,
        source_by_id,
        "missing field: source_id",
        mutate_pack=lambda candidate: candidate["train"]["rows"][0].pop("source_id"),
    )
    expect_invalid(
        "stale source row hash",
        pack,
        source_by_id,
        "source row hash mismatch",
        mutate_pack=lambda candidate: candidate["train"]["rows"][0].update(
            {"source_row_hash": "sha256:" + "0" * 64}
        ),
    )
    expect_invalid(
        "oversized local test pack",
        pack,
        source_by_id,
        "oversized local test pack",
        mutate_pack=lambda candidate: candidate["limits"].update({"max_total_pack_bytes": 1}),
    )


def main() -> int:
    validate_doc_and_schema()
    source_manifest = load_json(SOURCE_MANIFEST)
    source_by_id = validate_manifest_payload(source_manifest, require_current_inventory=True)
    pack = load_json(PACK_MANIFEST)
    validate_pack_payload(pack, source_by_id)
    validate_negative_cases(pack, source_by_id)
    print("source-gated tiny training pack validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"source-gated tiny training pack validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
