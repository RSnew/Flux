#!/usr/bin/env python3
"""Promote a passing candidate ADPT into the stable registry tier."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import adpt_v1
import golden_regression
import make_adpt_fixtures


SUMMARY_FIELDS = (
    "schema_version",
    "summary_kind",
    "created_at",
    "registry_root",
    "report_path",
    "promoted",
    "archived",
    "removed",
    "latest_stable",
    "ok",
)

ADAPTER_MOVE_FIELDS = (
    "adapter_id",
    "from_path",
    "to_path",
    "status",
    "version",
    "sha256",
    "size_bytes",
)

LATEST_STABLE_FIELDS = (
    "adapter_id",
    "domain",
    "base_model_id",
    "status",
    "version",
    "path",
)


class PromoteStableError(Exception):
    """Raised when a candidate cannot be promoted safely."""

    def __init__(self, message: str, *, exit_code: int = 1):
        super().__init__(message)
        self.exit_code = exit_code


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError as exc:
        raise PromoteStableError(f"invalid JSON: {path}: {exc}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_report_path(raw_path: str, *, report_path: Path) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    cwd_path = Path.cwd() / path
    if cwd_path.exists():
        return cwd_path
    return report_path.parent / path


def require_registry_member(path: Path, registry_root: Path, status: str) -> None:
    expected_parent = (registry_root / status).resolve(strict=False)
    actual_parent = path.parent.resolve(strict=False)
    if actual_parent != expected_parent:
        raise PromoteStableError(
            "promotion requires registry-local paths: "
            f"{path} must be directly under {registry_root / status}"
        )


def canonical_metadata(metadata: dict[str, Any]) -> bytes:
    return json.dumps(metadata, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def repack_adpt_with_metadata(source_path: Path, metadata: dict[str, Any]) -> bytes:
    package = adpt_v1.parse_adpt(source_path)
    if metadata["rank"] != package.header.rank:
        raise PromoteStableError("metadata.rank must match source ADPT rank")
    if metadata["dtype"] != package.header.dtype:
        raise PromoteStableError("metadata.dtype must match source ADPT dtype")

    source = source_path.read_bytes()
    metadata_bytes = canonical_metadata(metadata)
    tensor_index_bytes = source[
        package.header.tensor_index_offset : package.header.tensor_index_offset
        + package.header.tensor_index_len
    ]
    tensor_data = source[
        package.header.tensor_data_offset : package.header.tensor_data_offset
        + package.header.tensor_data_len
    ]

    metadata_offset = make_adpt_fixtures.HEADER_LEN
    tensor_index_offset = make_adpt_fixtures.align(metadata_offset + len(metadata_bytes), 8)
    tensor_data_offset = make_adpt_fixtures.align(tensor_index_offset + len(tensor_index_bytes), 64)
    file_size = tensor_data_offset + len(tensor_data)
    output = bytearray(file_size)
    output[metadata_offset : metadata_offset + len(metadata_bytes)] = metadata_bytes
    output[tensor_index_offset : tensor_index_offset + len(tensor_index_bytes)] = tensor_index_bytes
    output[tensor_data_offset : tensor_data_offset + len(tensor_data)] = tensor_data

    header = make_adpt_fixtures.HEADER_STRUCT.pack(
        make_adpt_fixtures.MAGIC,
        make_adpt_fixtures.VERSION,
        make_adpt_fixtures.HEADER_LEN,
        0,
        len(metadata["adapter_id"].encode("utf-8")),
        len(metadata["domain"].encode("utf-8")),
        len(metadata["base"].encode("utf-8")),
        make_adpt_fixtures.DTYPE_CODES[metadata["dtype"]],
        metadata["rank"],
        package.header.tensor_count,
        len(metadata_bytes),
        len(tensor_index_bytes),
        len(tensor_data),
        metadata_offset,
        tensor_index_offset,
        tensor_data_offset,
        b"\x00" * make_adpt_fixtures.CHECKSUM_LEN,
        b"\x00" * 16,
    )
    output[: make_adpt_fixtures.HEADER_LEN] = header
    checksum = hashlib.sha256(output).digest()
    output[
        make_adpt_fixtures.CHECKSUM_OFFSET : make_adpt_fixtures.CHECKSUM_OFFSET
        + make_adpt_fixtures.CHECKSUM_LEN
    ] = checksum

    parsed = adpt_v1.parse_adpt_buffer(bytes(output), source_path)
    if parsed.metadata["status"] != metadata["status"]:
        raise PromoteStableError("repacked ADPT metadata status mismatch")
    return bytes(output)


def unique_supersedes(candidate_metadata: dict[str, Any], stable_adapter_id: str) -> list[str]:
    supersedes = candidate_metadata.get("supersedes", [])
    if not isinstance(supersedes, list):
        raise PromoteStableError("candidate metadata.supersedes must be an array")
    ordered: list[str] = []
    for value in [*supersedes, stable_adapter_id]:
        if not isinstance(value, str) or not value:
            raise PromoteStableError("candidate metadata.supersedes entries must be non-empty strings")
        if value not in ordered:
            ordered.append(value)
    return ordered


def promoted_metadata(
    candidate: adpt_v1.ADPTPackage,
    stable: adpt_v1.ADPTPackage,
    report: dict[str, Any],
) -> dict[str, Any]:
    metadata = dict(candidate.metadata)
    metadata["status"] = "stable"
    metadata["supersedes"] = unique_supersedes(metadata, stable.metadata["adapter_id"])
    metadata["eval_score"] = {
        "name": report["eval"]["eval_name"],
        "score": report["eval"]["candidate_score"],
        "threshold": report["eval"]["threshold"],
        "passed": report["eval"]["passed"],
    }
    return metadata


def archived_metadata(stable: adpt_v1.ADPTPackage) -> dict[str, Any]:
    metadata = dict(stable.metadata)
    metadata["status"] = "archive"
    return metadata


def write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp")
    temp_path.write_bytes(data)
    temp_path.replace(path)


def move_summary(
    *,
    adapter_id: str,
    from_path: Path,
    to_path: Path,
    status: str,
    version: str,
) -> dict[str, Any]:
    summary = {
        "adapter_id": adapter_id,
        "from_path": str(from_path),
        "to_path": str(to_path),
        "status": status,
        "version": version,
        "sha256": sha256_file(to_path),
        "size_bytes": to_path.stat().st_size,
    }
    return {field: summary[field] for field in ADAPTER_MOVE_FIELDS}


def validate_report_for_promotion(
    report: dict[str, Any],
    *,
    candidate: adpt_v1.ADPTPackage,
    stable: adpt_v1.ADPTPackage,
) -> None:
    golden_regression.validate_golden_regression_report(report)
    if report["eval"]["promotion_blocked"]:
        reasons = ",".join(report["eval"]["block_reasons"])
        raise PromoteStableError(
            f"promotion report blocks stable promotion: {reasons}",
            exit_code=2,
        )
    if not report["eval"]["passed"]:
        raise PromoteStableError("promotion report must have eval.passed true")
    expected_pairs = (
        ("candidate", candidate, "candidate"),
        ("stable", stable, "stable"),
    )
    for label, package, expected_status in expected_pairs:
        summary = report[label]
        metadata = package.metadata
        if metadata["adapter_id"] != summary["adapter_id"]:
            raise PromoteStableError(f"{label} adapter_id does not match report")
        if metadata["status"] != expected_status:
            raise PromoteStableError(f"{label} ADPT status must be {expected_status}")
        if summary["status"] != expected_status:
            raise PromoteStableError(f"{label} report status must be {expected_status}")
        if metadata["version"] != summary["version"]:
            raise PromoteStableError(f"{label} version does not match report")
    for field in ("domain", "base"):
        if candidate.metadata[field] != stable.metadata[field]:
            raise PromoteStableError(f"candidate/stable metadata.{field} mismatch")
    if candidate.metadata["domain"] != report["domain"]:
        raise PromoteStableError("candidate domain does not match report")
    if candidate.metadata["base"] != report["base_model_id"]:
        raise PromoteStableError("candidate base_model_id does not match report")


def promote_stable(
    report_path: str | Path,
    *,
    registry_root: str | Path,
    created_at: str = "2026-07-08T00:00:00Z",
) -> dict[str, Any]:
    report_file = Path(report_path)
    registry = Path(registry_root)
    if not registry.exists() or not registry.is_dir():
        raise PromoteStableError(f"registry root is not a directory: {registry}")

    report = load_json(report_file)
    if not isinstance(report, dict):
        raise PromoteStableError("promotion report must be a JSON object")

    candidate_path = resolve_report_path(report["candidate"]["path"], report_path=report_file)
    stable_path = resolve_report_path(report["stable"]["path"], report_path=report_file)
    require_registry_member(candidate_path, registry, "candidate")
    require_registry_member(stable_path, registry, "stable")

    candidate = adpt_v1.parse_adpt(candidate_path)
    stable = adpt_v1.parse_adpt(stable_path)
    validate_report_for_promotion(report, candidate=candidate, stable=stable)

    promoted = promoted_metadata(candidate, stable, report)
    archived = archived_metadata(stable)
    promoted_path = registry / "stable" / f"{promoted['adapter_id']}.adpt"
    archived_path = registry / "archive" / f"{archived['adapter_id']}.adpt"

    write_bytes_atomic(promoted_path, repack_adpt_with_metadata(candidate_path, promoted))
    write_bytes_atomic(archived_path, repack_adpt_with_metadata(stable_path, archived))

    removed: list[str] = []
    for source in (candidate_path, stable_path):
        if source.exists() and source not in {promoted_path, archived_path}:
            source.unlink()
            removed.append(str(source))

    scanned = adpt_v1.AdapterRegistry.scan(registry)
    latest = scanned.latest_stable(
        report["domain"],
        report["base_model_id"],
        as_of=promoted["valid_from"],
    )
    if latest.adapter_id != promoted["adapter_id"]:
        raise PromoteStableError(
            "registry latest_stable did not switch to promoted candidate: "
            f"{latest.adapter_id} != {promoted['adapter_id']}"
        )

    latest_json = {
        "adapter_id": latest.adapter_id,
        "domain": latest.domain,
        "base_model_id": latest.base_model_id,
        "status": latest.status,
        "version": latest.version,
        "path": str(latest.path),
    }
    summary = {
        "schema_version": 1,
        "summary_kind": "stable_promotion",
        "created_at": created_at,
        "registry_root": str(registry),
        "report_path": str(report_file),
        "promoted": move_summary(
            adapter_id=promoted["adapter_id"],
            from_path=candidate_path,
            to_path=promoted_path,
            status="stable",
            version=promoted["version"],
        ),
        "archived": move_summary(
            adapter_id=archived["adapter_id"],
            from_path=stable_path,
            to_path=archived_path,
            status="archive",
            version=archived["version"],
        ),
        "removed": removed,
        "latest_stable": {field: latest_json[field] for field in LATEST_STABLE_FIELDS},
        "ok": True,
    }
    return {field: summary[field] for field in SUMMARY_FIELDS}


def promotion_summary_json(summary: dict[str, Any]) -> str:
    return json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Passing golden regression report JSON")
    parser.add_argument("--registry-root", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--created-at", default="2026-07-08T00:00:00Z")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    summary = promote_stable(
        args.report,
        registry_root=args.registry_root,
        created_at=args.created_at,
    )
    output = promotion_summary_json(summary)
    if args.output is None:
        print(output, end="")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        PromoteStableError,
        OSError,
        ValueError,
        adpt_v1.ADPTParseError,
        golden_regression.GoldenRegressionError,
    ) as exc:
        code = exc.exit_code if isinstance(exc, PromoteStableError) else 1
        print(f"stable promotion failed: {exc}", file=sys.stderr)
        raise SystemExit(code)
