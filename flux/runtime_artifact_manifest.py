#!/usr/bin/env python3
"""No-side-effect artifact manifest contract for captured runtime outputs."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_invocation_result_capture import (
    RECORD_TYPE as RESULT_CAPTURE_RECORD_TYPE,
    TASK_ID as RESULT_CAPTURE_TASK_ID,
)
from flux.runtime_job_readback import ARTIFACT_FIELDS
from flux.runtime_job_state import TERMINAL_STATUSES
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.14 Runtime Artifact Manifest Contract"
RECORD_TYPE = "runtime_artifact_manifest"
MAX_ARTIFACT_ITEMS = len(ARTIFACT_FIELDS)
MAX_ARTIFACT_BYTE_COUNT = 16 * 1024 * 1024
MAX_ARTIFACT_TOTAL_BYTES = 16 * 1024 * 1024
MODEL_PAYLOAD_SUFFIXES = frozenset((".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".bin", ".mlx", ".adpt"))
MANIFEST_FIELDS = frozenset(
    (
        "job_id",
        "result_capture_hash",
        "invocation_plan_hash",
        "backend",
        "status",
        "runtime_state_root",
        "artifact_paths",
        "items",
    )
)
ITEM_FIELDS = frozenset(("path_ref", "artifact_kind", "content_type", "byte_count", "sha256", "created_at"))
ALLOWED_CONTENT_TYPES = {
    "generated_text": frozenset(("text/plain; charset=utf-8",)),
    "log": frozenset(("text/plain; charset=utf-8", "application/json")),
    "metrics": frozenset(("application/json",)),
}
FORBIDDEN_INLINE_FIELDS = frozenset(
    (
        "prompt",
        "prompt_text",
        "raw_prompt",
        "raw_prompt_text",
        "generated",
        "generated_response",
        "generated_response_text",
        "output",
        "output_text",
        "response",
        "response_text",
        "text",
        "content",
        "body",
        "payload",
        "bytes",
        "model_weights",
        "adapter_payload",
        "copied_external_runtime_state",
    )
)
CREATED_AT_RE = re.compile(r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
SCOPE_SIDE_EFFECTS = {
    "backend_invocations": 0,
    "generation_started": False,
    "ledger_appends": 0,
    "artifact_files_created": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "model_files_copied": 0,
    "downloads": 0,
}


class RuntimeArtifactManifestError(ValueError):
    """Raised when artifact manifest metadata would not be accepted."""

    def __init__(self, manifest_plan: dict[str, Any]) -> None:
        self.manifest_plan = manifest_plan
        codes = ", ".join(reason["code"] for reason in manifest_plan.get("blocked_reasons", []))
        super().__init__(f"runtime artifact manifest rejected: {codes}")


def _blocked_reason(
    code: str,
    stage: str,
    field: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    reason: dict[str, Any] = {
        "code": code,
        "stage": stage,
        "field": field,
        "message": message,
    }
    if details is not None:
        reason["details"] = details
    return reason


def _canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _is_sha256(value: Any) -> bool:
    if not isinstance(value, str) or not value.startswith("sha256:"):
        return False
    digest = value.removeprefix("sha256:")
    return len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)


def _is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_bounded_int(value: Any, *, upper: int) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and 0 <= value <= upper


def _validate_result_capture(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "result_capture_record",
                "artifact manifests require one successful 15.13 result capture record",
            )
        )
        return None

    capture = deepcopy(value)
    required_markers = {
        "schema_version": 1,
        "record_type": RESULT_CAPTURE_RECORD_TYPE,
        "task_id": RESULT_CAPTURE_TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "would_capture": True,
        "blocked_reasons": [],
    }
    invalid_fields = []
    for field, expected in required_markers.items():
        actual = capture.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "15.13_markers",
                "15.13 result capture must be successful, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return None

    metadata = capture.get("completion_input_metadata")
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "completion_input_metadata",
                "15.13 result capture must expose completion input metadata",
            )
        )
        return None

    result_capture_hash = capture.get("result_capture_hash")
    if not _is_sha256(result_capture_hash):
        blocked.append(
            _blocked_reason(
                "result_capture_hash_invalid",
                "result_capture",
                "result_capture_hash",
                "15.13 result capture must expose a sha256 result_capture_hash",
            )
        )
    elif result_capture_hash != _canonical_hash(metadata):
        blocked.append(
            _blocked_reason(
                "result_capture_hash_mismatch",
                "result_capture",
                "result_capture_hash",
                "15.13 result_capture_hash must match completion_input_metadata",
            )
        )

    status = metadata.get("terminal_status")
    if not isinstance(status, str) or status not in TERMINAL_STATUSES:
        blocked.append(
            _blocked_reason(
                "terminal_status_invalid",
                "result_capture",
                "completion_input_metadata.terminal_status",
                "15.13 completion metadata must carry a terminal status",
                details={"status": status},
            )
        )

    comparisons = (
        ("job_id", capture.get("job_id"), metadata.get("job_id")),
        ("invocation_plan_hash", capture.get("invocation_plan_hash"), metadata.get("invocation_plan_hash")),
        ("backend", capture.get("backend"), metadata.get("backend")),
        ("status", capture.get("status"), metadata.get("terminal_status")),
    )
    mismatches = [
        {"field": field, "top_level": top_level, "metadata": nested}
        for field, top_level, nested in comparisons
        if top_level != nested
    ]
    if mismatches:
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "completion_input_metadata",
                "15.13 top-level result capture fields must match completion metadata",
                details={"mismatches": mismatches},
            )
        )

    if not isinstance(metadata.get("artifact_paths"), dict):
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "result_capture",
                "completion_input_metadata.artifact_paths",
                "15.13 completion metadata must expose artifact_paths",
            )
        )

    return capture if not blocked else None


def _validate_external_artifact_ref(
    value: Any,
    *,
    field: str,
    job_id: str,
    expected_ref: Any,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "manifest_items",
                field,
                "manifest path_ref must be an external runtime-state reference",
            )
        )
        return None

    ref = deepcopy(value)
    relative_path = ref.get("relative_path")
    expected_prefix = f"artifacts/{job_id}/"
    if ref.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "manifest_items",
                f"{field}.kind",
                "manifest path_ref kind must be external_runtime_state_ref",
            )
        )
    if ref.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "manifest_items",
                f"{field}.root",
                "manifest path_ref must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "manifest_items",
                f"{field}.relative_path",
                "manifest path_ref relative_path must be non-empty and non-absolute",
            )
        )
        return ref
    if ".." in Path(relative_path).parts or not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "manifest_items",
                f"{field}.relative_path",
                "manifest path_ref must stay under artifacts/<job_id>/",
                details={"expected_prefix": expected_prefix, "actual": relative_path},
            )
        )
    if ref.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "manifest_items",
                f"{field}.uri",
                "manifest path_ref URI must match relative_path",
            )
        )
    if ref.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "manifest_items",
                f"{field}.payload_present_in_repo",
                "manifest artifacts must remain outside the repository",
            )
        )
    if Path(relative_path).suffix.lower() in MODEL_PAYLOAD_SUFFIXES:
        blocked.append(
            _blocked_reason(
                "model_or_adapter_payload_ref",
                "manifest_items",
                f"{field}.relative_path",
                "manifest items must not reference model weights or adapter payloads",
            )
        )
    if isinstance(expected_ref, dict) and ref != expected_ref:
        blocked.append(
            _blocked_reason(
                "manifest_path_mismatch",
                "manifest_items",
                field,
                "manifest path_ref must exactly match the 15.13 accepted artifact path",
            )
        )
    return ref


def _expected_manifest_paths(capture_record: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(capture_record, dict):
        return {}
    metadata = capture_record.get("completion_input_metadata")
    if not isinstance(metadata, dict) or not isinstance(metadata.get("artifact_paths"), dict):
        return {}
    return {name: deepcopy(ref) for name, ref in metadata["artifact_paths"].items() if ref is not None}


def _forbidden_fields(value: dict[str, Any]) -> list[str]:
    return sorted(FORBIDDEN_INLINE_FIELDS & set(value))


def _validate_manifest_item(
    value: Any,
    *,
    index: int,
    job_id: str,
    expected_paths: dict[str, Any],
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_item_invalid",
                "manifest_items",
                f"items[{index}]",
                "manifest items must be metadata objects",
            )
        )
        return None

    item = deepcopy(value)
    forbidden = _forbidden_fields(item)
    if forbidden:
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "manifest_items",
                f"items[{index}]",
                "manifest items must not inline raw prompt text, generated response text, or payload bytes",
                details={"forbidden_fields": forbidden},
            )
        )
    missing = sorted(ITEM_FIELDS - set(item))
    extra = sorted((set(item) - ITEM_FIELDS) - FORBIDDEN_INLINE_FIELDS)
    if missing or extra or forbidden:
        blocked.append(
            _blocked_reason(
                "artifact_item_invalid",
                "manifest_items",
                f"items[{index}]",
                "manifest items must match the artifact metadata field set",
                details={"missing": missing, "extra": extra, "forbidden": forbidden},
            )
        )
        if missing:
            return None

    artifact_kind = item.get("artifact_kind")
    if artifact_kind not in ARTIFACT_FIELDS:
        blocked.append(
            _blocked_reason(
                "artifact_kind_invalid",
                "manifest_items",
                f"items[{index}].artifact_kind",
                "manifest artifact_kind must match a 15.1 artifact field",
                details={"artifact_kind": artifact_kind},
            )
        )
    content_type = item.get("content_type")
    allowed_types = ALLOWED_CONTENT_TYPES.get(artifact_kind, frozenset())
    if not _is_non_empty_string(content_type) or content_type not in allowed_types:
        blocked.append(
            _blocked_reason(
                "artifact_content_type_invalid",
                "manifest_items",
                f"items[{index}].content_type",
                "manifest content_type must match the artifact kind",
                details={"artifact_kind": artifact_kind, "content_type": content_type},
            )
        )
    byte_count = item.get("byte_count")
    if not _is_bounded_int(byte_count, upper=MAX_ARTIFACT_BYTE_COUNT):
        blocked.append(
            _blocked_reason(
                "artifact_byte_count_out_of_bounds",
                "manifest_items",
                f"items[{index}].byte_count",
                "manifest byte_count must be a bounded non-negative integer",
                details={"max_artifact_byte_count": MAX_ARTIFACT_BYTE_COUNT, "actual": byte_count},
            )
        )
    if not _is_sha256(item.get("sha256")):
        blocked.append(
            _blocked_reason(
                "artifact_sha256_invalid",
                "manifest_items",
                f"items[{index}].sha256",
                "manifest item sha256 must use sha256:<64 lowercase hex>",
            )
        )
    created_at = item.get("created_at")
    if not isinstance(created_at, str) or CREATED_AT_RE.match(created_at) is None:
        blocked.append(
            _blocked_reason(
                "artifact_created_at_invalid",
                "manifest_items",
                f"items[{index}].created_at",
                "manifest item created_at must be an ISO-8601 UTC timestamp",
            )
        )

    expected_ref = expected_paths.get(artifact_kind) if isinstance(artifact_kind, str) else None
    ref = _validate_external_artifact_ref(
        item.get("path_ref"),
        field=f"items[{index}].path_ref",
        job_id=job_id,
        expected_ref=expected_ref,
        blocked=blocked,
    )
    if artifact_kind in ARTIFACT_FIELDS and expected_ref is None:
        blocked.append(
            _blocked_reason(
                "manifest_entries_mismatch",
                "manifest_items",
                f"items[{index}].artifact_kind",
                "manifest contains an item not present in the 15.13 artifact paths",
                details={"artifact_kind": artifact_kind},
            )
        )
    if ref is not None:
        item["path_ref"] = ref
    return item


def _validate_manifest(
    value: Any,
    *,
    capture_record: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "manifest_invalid",
                "artifact_manifest",
                "artifact_manifest",
                "artifact manifest must be a metadata object",
            )
        )
        return None, None

    manifest = deepcopy(value)
    forbidden = _forbidden_fields(manifest)
    if forbidden:
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "artifact_manifest",
                ",".join(forbidden),
                "artifact manifest must not inline raw prompt text, generated response text, or payload bytes",
            )
        )
    missing = sorted(MANIFEST_FIELDS - set(manifest))
    extra = sorted((set(manifest) - MANIFEST_FIELDS) - FORBIDDEN_INLINE_FIELDS)
    if missing or extra or forbidden:
        blocked.append(
            _blocked_reason(
                "manifest_invalid",
                "artifact_manifest",
                "artifact_manifest",
                "artifact manifest must match the 15.14 manifest field set",
                details={"missing": missing, "extra": extra, "forbidden": forbidden},
            )
        )
        if missing:
            return None, None

    metadata = capture_record.get("completion_input_metadata") if isinstance(capture_record, dict) else None
    if not isinstance(metadata, dict):
        blocked.append(
            _blocked_reason(
                "result_capture_contract_violation",
                "result_capture",
                "completion_input_metadata",
                "artifact manifest validation requires accepted 15.13 completion metadata",
            )
        )
        metadata = {}

    expected_bindings = {
        "job_id": metadata.get("job_id"),
        "result_capture_hash": capture_record.get("result_capture_hash") if isinstance(capture_record, dict) else None,
        "invocation_plan_hash": metadata.get("invocation_plan_hash"),
        "backend": metadata.get("backend"),
        "status": metadata.get("terminal_status"),
        "runtime_state_root": RUNTIME_ROOT,
    }
    mismatches = [
        {"field": field, "expected": expected, "actual": manifest.get(field)}
        for field, expected in expected_bindings.items()
        if expected is not None and manifest.get(field) != expected
    ]
    if mismatches:
        blocked.append(
            _blocked_reason(
                "manifest_binding_mismatch",
                "artifact_manifest",
                "capture_binding",
                "artifact manifest must bind to the 15.13 result capture",
                details={"mismatches": mismatches},
            )
        )

    status = manifest.get("status")
    if not isinstance(status, str) or status not in TERMINAL_STATUSES:
        blocked.append(
            _blocked_reason(
                "terminal_status_invalid",
                "artifact_manifest",
                "status",
                "artifact manifest status must be terminal",
                details={"status": status},
            )
        )

    if manifest.get("artifact_paths") != metadata.get("artifact_paths"):
        blocked.append(
            _blocked_reason(
                "artifact_paths_mismatch",
                "artifact_manifest",
                "artifact_paths",
                "artifact manifest must carry the exact artifact_paths accepted by 15.13",
            )
        )

    expected_paths = _expected_manifest_paths(capture_record)
    items = manifest.get("items")
    if not isinstance(items, list):
        blocked.append(
            _blocked_reason(
                "manifest_items_invalid",
                "manifest_items",
                "items",
                "artifact manifest items must be a list",
            )
        )
        return manifest, None
    if len(items) > MAX_ARTIFACT_ITEMS:
        blocked.append(
            _blocked_reason(
                "artifact_count_out_of_bounds",
                "manifest_items",
                "items",
                "artifact manifest item count exceeds the 15.1 artifact field count",
                details={"max_artifact_items": MAX_ARTIFACT_ITEMS, "actual": len(items)},
            )
        )

    normalized_items = []
    seen_kinds: set[str] = set()
    total_bytes = 0
    for index, item_value in enumerate(items):
        item = _validate_manifest_item(
            item_value,
            index=index,
            job_id=manifest.get("job_id") if isinstance(manifest.get("job_id"), str) else "",
            expected_paths=expected_paths,
            blocked=blocked,
        )
        if item is None:
            continue
        artifact_kind = item.get("artifact_kind")
        if isinstance(artifact_kind, str):
            if artifact_kind in seen_kinds:
                blocked.append(
                    _blocked_reason(
                        "manifest_entries_mismatch",
                        "manifest_items",
                        f"items[{index}].artifact_kind",
                        "manifest must not duplicate artifact kinds",
                        details={"artifact_kind": artifact_kind},
                    )
                )
            seen_kinds.add(artifact_kind)
        if _is_bounded_int(item.get("byte_count"), upper=MAX_ARTIFACT_BYTE_COUNT):
            total_bytes += item["byte_count"]
        normalized_items.append(item)

    expected_kinds = set(expected_paths)
    if seen_kinds != expected_kinds:
        blocked.append(
            _blocked_reason(
                "manifest_entries_mismatch",
                "manifest_items",
                "items",
                "manifest item artifact kinds must exactly cover non-null 15.13 artifact paths",
                details={"missing": sorted(expected_kinds - seen_kinds), "extra": sorted(seen_kinds - expected_kinds)},
            )
        )
    if total_bytes > MAX_ARTIFACT_TOTAL_BYTES:
        blocked.append(
            _blocked_reason(
                "artifact_total_bytes_out_of_bounds",
                "manifest_items",
                "items",
                "artifact manifest total byte count is too large for the local control contract",
                details={"max_artifact_total_bytes": MAX_ARTIFACT_TOTAL_BYTES, "actual": total_bytes},
            )
        )

    normalized_items = sorted(normalized_items, key=lambda item: item.get("artifact_kind", ""))
    metadata_out = {
        "job_id": manifest.get("job_id"),
        "result_capture_hash": manifest.get("result_capture_hash"),
        "invocation_plan_hash": manifest.get("invocation_plan_hash"),
        "backend": manifest.get("backend"),
        "terminal_status": manifest.get("status"),
        "runtime_state_root": manifest.get("runtime_state_root"),
        "artifact_paths": deepcopy(manifest.get("artifact_paths")),
        "artifact_count": len(normalized_items),
        "total_byte_count": total_bytes,
        "items": normalized_items,
    }
    manifest["items"] = normalized_items
    return manifest, metadata_out


def plan_runtime_artifact_manifest(
    result_capture: dict[str, Any],
    artifact_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Validate one artifact manifest metadata object without side effects."""

    capture_copy = deepcopy(result_capture)
    manifest_copy = deepcopy(artifact_manifest)
    blocked: list[dict[str, Any]] = []

    capture_record = _validate_result_capture(capture_copy, blocked)
    manifest, manifest_metadata = _validate_manifest(manifest_copy, capture_record=capture_record, blocked=blocked)

    artifact_manifest_hash = None
    if not blocked and manifest_metadata is not None:
        artifact_manifest_hash = _canonical_hash(manifest_metadata)

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": manifest.get("job_id") if isinstance(manifest, dict) else None,
        "result_capture_hash": manifest.get("result_capture_hash") if isinstance(manifest, dict) else None,
        "invocation_plan_hash": manifest.get("invocation_plan_hash") if isinstance(manifest, dict) else None,
        "backend": manifest.get("backend") if isinstance(manifest, dict) else None,
        "status": manifest.get("status") if isinstance(manifest, dict) else None,
        "artifact_paths": deepcopy(manifest.get("artifact_paths")) if isinstance(manifest, dict) else None,
        "artifact_manifest_metadata": manifest_metadata if not blocked else None,
        "artifact_manifest_hash": artifact_manifest_hash,
        "would_accept_manifest": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_artifact_manifest(
    result_capture: dict[str, Any],
    artifact_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Return the manifest plan or raise when artifact metadata is blocked."""

    manifest_plan = plan_runtime_artifact_manifest(result_capture, artifact_manifest)
    if not manifest_plan["would_accept_manifest"]:
        raise RuntimeArtifactManifestError(manifest_plan)
    return manifest_plan
