#!/usr/bin/env python3
"""Convert a candidate training manifest into a deterministic ADPT v1 package."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import make_adpt_fixtures


REQUIRED_MANIFEST_FIELDS = (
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

REQUIRED_DATASET_FIELDS = (
    "raw_dataset",
    "raw_dataset_sha256",
    "golden_set",
    "golden_set_sha256",
    "example_count",
    "golden_case_count",
)

REQUIRED_OUTPUT_FIELDS = ("kind", "path", "expected_adpt_path")
SHA256_RE = re.compile(r"^sha256:([0-9a-f]{64})$")
RUN_ID_RE = re.compile(r"^([0-9]{4}-[0-9]{2}-[0-9]{2})/([A-Za-z0-9_.-]+)$")


class CandidateConversionError(Exception):
    """Raised when a training manifest cannot be converted to ADPT v1."""


@dataclass(frozen=True)
class ConversionResult:
    manifest_path: Path
    output_path: Path
    adapter_id: str
    sha256: str
    size_bytes: int

    def to_json(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "manifest_path": str(self.manifest_path),
            "output_path": str(self.output_path),
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
        }


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise CandidateConversionError(f"manifest is not valid JSON: {path}: {exc}") from exc


def require_object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CandidateConversionError(f"{label} must be an object")
    return value


def require_fields(value: dict[str, Any], fields: tuple[str, ...], label: str) -> None:
    for field in fields:
        if field not in value:
            raise CandidateConversionError(f"missing {label} field: {field}")


def require_non_empty_string(value: dict[str, Any], field: str, label: str) -> str:
    raw = value.get(field)
    if not isinstance(raw, str) or not raw:
        raise CandidateConversionError(f"{label}.{field} must be a non-empty string")
    return raw


def require_positive_int(value: dict[str, Any], field: str, label: str) -> int:
    raw = value.get(field)
    if not isinstance(raw, int) or isinstance(raw, bool) or raw <= 0:
        raise CandidateConversionError(f"{label}.{field} must be a positive integer")
    return raw


def strip_sha256_prefix(value: str, label: str) -> str:
    match = SHA256_RE.fullmatch(value)
    if not match:
        raise CandidateConversionError(f"{label} must be sha256:<64 lowercase hex>")
    return match.group(1)


def run_date_from_manifest(manifest: dict[str, Any]) -> str:
    run_id = require_non_empty_string(manifest, "run_id", "manifest")
    domain = require_non_empty_string(manifest, "domain", "manifest")
    match = RUN_ID_RE.fullmatch(run_id)
    if not match:
        raise CandidateConversionError("manifest.run_id must be YYYY-MM-DD/<domain>")
    run_date, run_domain = match.groups()
    if run_domain != domain:
        raise CandidateConversionError(
            f"manifest.run_id domain mismatch: run_id={run_domain} domain={domain}"
        )
    return run_date


def validate_manifest_for_conversion(manifest: dict[str, Any]) -> None:
    require_fields(manifest, REQUIRED_MANIFEST_FIELDS, "manifest")
    if manifest["schema_version"] != 1:
        raise CandidateConversionError("manifest.schema_version must be 1")
    if manifest["manifest_kind"] != "candidate_training_manifest":
        raise CandidateConversionError("manifest.manifest_kind must be candidate_training_manifest")
    if manifest["status"] != "candidate":
        raise CandidateConversionError("manifest.status must be candidate")
    if manifest["dtype"] != "f16":
        raise CandidateConversionError("candidate-to-ADPT v0 supports f16 dtype only")

    for field in ("candidate_id", "created_at", "domain", "base_model_id", "dataset_hash"):
        require_non_empty_string(manifest, field, "manifest")
    require_positive_int(manifest, "rank", "manifest")
    strip_sha256_prefix(manifest["dataset_hash"], "manifest.dataset_hash")
    run_date_from_manifest(manifest)

    dataset = require_object(manifest["dataset"], "manifest.dataset")
    require_fields(dataset, REQUIRED_DATASET_FIELDS, "manifest.dataset")
    for field in ("raw_dataset", "raw_dataset_sha256", "golden_set", "golden_set_sha256"):
        require_non_empty_string(dataset, field, "manifest.dataset")
    strip_sha256_prefix(dataset["raw_dataset_sha256"], "manifest.dataset.raw_dataset_sha256")
    strip_sha256_prefix(dataset["golden_set_sha256"], "manifest.dataset.golden_set_sha256")
    require_positive_int(dataset, "example_count", "manifest.dataset")
    require_positive_int(dataset, "golden_case_count", "manifest.dataset")

    if not isinstance(manifest["train_config"], dict) or not manifest["train_config"]:
        raise CandidateConversionError("manifest.train_config must be a non-empty object")
    if not isinstance(manifest["eval_config"], dict) or not manifest["eval_config"]:
        raise CandidateConversionError("manifest.eval_config must be a non-empty object")

    output_artifact = require_object(manifest["output_artifact"], "manifest.output_artifact")
    require_fields(output_artifact, REQUIRED_OUTPUT_FIELDS, "manifest.output_artifact")
    for field in REQUIRED_OUTPUT_FIELDS:
        require_non_empty_string(output_artifact, field, "manifest.output_artifact")


def adapter_name(adapter_id: str) -> str:
    pieces = re.split(r"[_\-.]+", adapter_id)
    return " ".join(piece.capitalize() for piece in pieces if piece)


def eval_score_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    eval_config = manifest["eval_config"]
    metric = str(eval_config.get("metric", "candidate-regression-pending"))
    threshold = float(eval_config.get("min_score", 0.0))
    score_present = "score" in eval_config
    score = float(eval_config.get("score", 0.0))
    return {
        "name": metric,
        "score": round(score, 6),
        "threshold": round(threshold, 6),
        "passed": bool(score_present and score >= threshold),
    }


def metadata_from_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    validate_manifest_for_conversion(manifest)
    run_date = run_date_from_manifest(manifest)
    dataset = manifest["dataset"]
    dataset_hash = strip_sha256_prefix(manifest["dataset_hash"], "manifest.dataset_hash")
    return {
        "name": adapter_name(manifest["candidate_id"]),
        "adapter_id": manifest["candidate_id"],
        "domain": manifest["domain"],
        "base": manifest["base_model_id"],
        "status": "candidate",
        "version": f"v{run_date.replace('-', '')}",
        "valid_from": run_date,
        "rank": manifest["rank"],
        "dtype": manifest["dtype"],
        "confidence": 0.5,
        "supersedes": [],
        "source_dataset": {
            "name": f"{manifest['domain']}-{run_date}-candidate",
            "uri": f"manifest://{manifest['run_id']}#{manifest['candidate_id']}",
            "sha256": dataset_hash,
            "rows": dataset["example_count"],
        },
        "eval_score": eval_score_from_manifest(manifest),
        "created_at": manifest["created_at"],
    }


def fixture_spec_from_manifest(manifest: dict[str, Any]) -> make_adpt_fixtures.FixtureSpec:
    metadata = metadata_from_manifest(manifest)
    rank = metadata["rank"]
    domain = metadata["domain"]
    return make_adpt_fixtures.FixtureSpec(
        status_dir="candidate",
        filename="candidate.adpt",
        metadata=metadata,
        tensors=(
            make_adpt_fixtures.TensorSpec(
                f"lora.{domain}.candidate.layers.0.attention.wq.a",
                (rank, 4),
                "lora_a",
            ),
            make_adpt_fixtures.TensorSpec(
                f"lora.{domain}.candidate.layers.0.attention.wq.b",
                (4, rank),
                "lora_b",
            ),
        ),
    )


def build_adpt_bytes_from_manifest(manifest: dict[str, Any]) -> bytes:
    return make_adpt_fixtures.build_adpt_bytes(fixture_spec_from_manifest(manifest))


def resolve_output_path(manifest_path: Path, manifest: dict[str, Any]) -> Path:
    output = require_object(manifest["output_artifact"], "manifest.output_artifact")
    output_dir = Path(output["path"])
    expected_adpt_path = Path(output["expected_adpt_path"])
    if expected_adpt_path.is_absolute():
        return expected_adpt_path
    if output_dir.is_absolute():
        return output_dir / expected_adpt_path
    return manifest_path.parent / output_dir / expected_adpt_path


def convert_manifest_to_adpt(
    manifest_path: str | Path,
    *,
    output_path: str | Path | None = None,
) -> ConversionResult:
    path = Path(manifest_path)
    manifest = require_object(load_json(path), "manifest")
    adpt_bytes = build_adpt_bytes_from_manifest(manifest)
    target = Path(output_path) if output_path is not None else resolve_output_path(path, manifest)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(adpt_bytes)
    return ConversionResult(
        manifest_path=path,
        output_path=target,
        adapter_id=manifest["candidate_id"],
        sha256=hashlib.sha256(adpt_bytes).hexdigest(),
        size_bytes=len(adpt_bytes),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Path to candidate_manifest.json")
    parser.add_argument(
        "--output",
        type=Path,
        help="Override output .adpt path instead of manifest.output_artifact",
    )
    args = parser.parse_args(argv)

    result = convert_manifest_to_adpt(args.manifest, output_path=args.output)
    print(json.dumps(result.to_json(), sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (CandidateConversionError, OSError, ValueError) as exc:
        print(f"candidate to ADPT conversion failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
