#!/usr/bin/env python3
"""No-side-effect capture contract for local backend invocation results."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from flux.runtime_backend_invocation_plan import (
    RECORD_TYPE as INVOCATION_PLAN_RECORD_TYPE,
    TASK_ID as INVOCATION_PLAN_TASK_ID,
)
from flux.runtime_job_completion_plan import MAX_RESOURCE_BYTES, MAX_TIMING_MS
from flux.runtime_job_readback import ARTIFACT_FIELDS, RESOURCE_FIELDS, TIMING_FIELDS
from flux.runtime_job_state import TERMINAL_STATUSES
from flux.runtime_state_preflight import RUNTIME_ROOT


TASK_ID = "15.13 Runtime Invocation Result Capture Contract"
RECORD_TYPE = "runtime_invocation_result_capture"
COMPLETION_TASK_ID = "15.10 Runtime Job Completion Plan Contract"
FORBIDDEN_RESULT_TEXT_FIELDS = frozenset(
    (
        "prompt",
        "prompt_text",
        "raw_prompt",
        "raw_prompt_text",
        "generated",
        "generated_text",
        "output",
        "output_text",
        "response",
        "response_text",
        "text",
    )
)
SCOPE_SIDE_EFFECTS = {
    "backend_invocations": 0,
    "generation_started": False,
    "ledger_appends": 0,
    "artifact_directories_created": 0,
    "external_state_mutations": 0,
    "model_files_copied": 0,
    "downloads": 0,
}


class RuntimeInvocationResultCaptureError(ValueError):
    """Raised when a backend result capture record would not be accepted."""

    def __init__(self, capture: dict[str, Any]) -> None:
        self.capture = capture
        codes = ", ".join(reason["code"] for reason in capture.get("blocked_reasons", []))
        super().__init__(f"runtime invocation result capture rejected: {codes}")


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


def _is_bounded_number(value: Any, *, upper: float) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float)) and 0 <= value <= upper


def _expected_invocation_token(plan: dict[str, Any], invocation_plan_hash: str) -> str | None:
    invocation = plan.get("invocation_plan")
    if not isinstance(invocation, dict):
        return None
    return _canonical_hash(
        {
            "job_id": invocation.get("job_id"),
            "claim_token": invocation.get("claim_token"),
            "prompt_envelope_hash": invocation.get("prompt_envelope_hash"),
            "backend": invocation.get("backend"),
            "base_model_id": invocation.get("base_model_id"),
            "adapter_ids": invocation.get("adapter_ids"),
            "invocation_plan_hash": invocation_plan_hash,
            "runtime_state_root": RUNTIME_ROOT,
        }
    )


def _validate_invocation_plan(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan_record",
                "result capture requires a successful 15.12 backend invocation plan",
            )
        )
        return None

    plan = deepcopy(value)
    required_markers = {
        "schema_version": 1,
        "record_type": INVOCATION_PLAN_RECORD_TYPE,
        "task_id": INVOCATION_PLAN_TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "would_invoke": True,
        "blocked_reasons": [],
    }
    invalid_fields = []
    for field, expected in required_markers.items():
        actual = plan.get(field)
        if actual != expected:
            invalid_fields.append({"field": field, "expected": expected, "actual": actual})
    if invalid_fields:
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "15.12_markers",
                "15.12 invocation plan must be successful, read-only, fixed-root, and unblocked",
                details={"invalid_fields": invalid_fields},
            )
        )
        return None

    invocation = plan.get("invocation_plan")
    if not isinstance(invocation, dict):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan",
                "15.12 invocation plan must expose the exact planned invocation object",
            )
        )
        return None

    invocation_plan_hash = plan.get("invocation_plan_hash")
    invocation_token = plan.get("invocation_token")
    if not _is_sha256(invocation_plan_hash):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan_hash",
                "15.12 invocation plan must expose a sha256 invocation_plan_hash",
            )
        )
    elif invocation_plan_hash != _canonical_hash(invocation):
        blocked.append(
            _blocked_reason(
                "invocation_plan_hash_mismatch",
                "invocation_plan",
                "invocation_plan_hash",
                "15.12 invocation_plan_hash must match invocation_plan",
            )
        )

    if not _is_sha256(invocation_token):
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_token",
                "15.12 invocation plan must expose a sha256 invocation_token",
            )
        )
    elif _is_sha256(invocation_plan_hash) and invocation_plan_hash == _canonical_hash(invocation):
        expected_token = _expected_invocation_token(plan, invocation_plan_hash)
        if invocation_token != expected_token:
            blocked.append(
                _blocked_reason(
                    "invocation_token_mismatch",
                    "invocation_plan",
                    "invocation_token",
                    "15.12 invocation_token must match the planned invocation",
                )
            )

    comparisons = (
        ("job_id", plan.get("job_id"), invocation.get("job_id")),
        ("backend", plan.get("backend"), invocation.get("backend")),
        ("base_model_id", plan.get("base_model_id"), invocation.get("base_model_id")),
        ("adapter_ids", plan.get("adapter_ids"), invocation.get("adapter_ids")),
        ("artifact_paths", plan.get("artifact_paths"), invocation.get("artifact_paths")),
    )
    mismatches = [
        {"field": field, "top_level": top_level, "invocation_plan": nested}
        for field, top_level, nested in comparisons
        if top_level != nested
    ]
    if mismatches:
        blocked.append(
            _blocked_reason(
                "invocation_plan_contract_violation",
                "invocation_plan",
                "invocation_plan",
                "15.12 top-level invocation fields must match invocation_plan",
                details={"mismatches": mismatches},
            )
        )

    return plan


def _validate_timings(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "result_timings_invalid",
                "backend_result",
                "timings",
                "captured timings must be an object",
            )
        )
        return None

    required = frozenset(TIMING_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "result_timings_invalid",
                "backend_result",
                "timings",
                "captured timings must match the 15.1 timing field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    for name in TIMING_FIELDS:
        timing = value[name]
        if timing is not None and not _is_bounded_number(timing, upper=MAX_TIMING_MS):
            blocked.append(
                _blocked_reason(
                    "result_timing_out_of_bounds",
                    "backend_result",
                    f"timings.{name}",
                    "captured timing values must be null or bounded non-negative numbers",
                    details={"max_timing_ms": MAX_TIMING_MS, "actual": timing},
                )
            )
    return deepcopy(value) if len(blocked) == before else None


def _validate_resource_snapshot(value: Any, blocked: list[dict[str, Any]]) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "resource_snapshot_invalid",
                "backend_result",
                "resource_snapshot",
                "captured resource_snapshot must be an object",
            )
        )
        return None

    required = frozenset(RESOURCE_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "resource_snapshot_invalid",
                "backend_result",
                "resource_snapshot",
                "captured resource_snapshot must match the 15.1 resource field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    for name in RESOURCE_FIELDS:
        resource = value[name]
        if isinstance(resource, bool) or not isinstance(resource, int) or resource < 0 or resource > MAX_RESOURCE_BYTES:
            blocked.append(
                _blocked_reason(
                    "resource_snapshot_out_of_bounds",
                    "backend_result",
                    f"resource_snapshot.{name}",
                    "captured resource values must be bounded non-negative integers",
                    details={"max_resource_bytes": MAX_RESOURCE_BYTES, "actual": resource},
                )
            )
    return deepcopy(value) if len(blocked) == before else None


def _validate_external_artifact_ref(
    value: Any,
    *,
    field: str,
    job_id: str,
    planned_ref: Any,
    blocked: list[dict[str, Any]],
    allow_null: bool,
) -> None:
    if value is None:
        if not allow_null:
            blocked.append(
                _blocked_reason(
                    "artifact_path_required",
                    "backend_result",
                    field,
                    "succeeded captures require external artifact path references",
                )
            )
        return
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "backend_result",
                field,
                "artifact path must be an external runtime-state reference or null",
            )
        )
        return

    relative_path = value.get("relative_path")
    expected_prefix = f"artifacts/{job_id}/"
    if value.get("kind") != "external_runtime_state_ref":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "backend_result",
                f"{field}.kind",
                "artifact path kind must be external_runtime_state_ref",
            )
        )
    if value.get("root") != RUNTIME_ROOT:
        blocked.append(
            _blocked_reason(
                "fixed_root_mismatch",
                "backend_result",
                f"{field}.root",
                "artifact path reference must use the fixed runtime state root",
            )
        )
    if not isinstance(relative_path, str) or not relative_path or relative_path.startswith("/"):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "backend_result",
                f"{field}.relative_path",
                "artifact path relative_path must be non-empty and non-absolute",
            )
        )
        return
    if ".." in Path(relative_path).parts or not relative_path.startswith(expected_prefix):
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "backend_result",
                f"{field}.relative_path",
                "artifact path relative_path must stay under artifacts/<job_id>/",
                details={"expected_prefix": expected_prefix, "actual": relative_path},
            )
        )
    if value.get("uri") != f"runtime-state://{relative_path}":
        blocked.append(
            _blocked_reason(
                "artifact_path_ref_invalid",
                "backend_result",
                f"{field}.uri",
                "artifact path URI must match relative_path",
            )
        )
    if value.get("payload_present_in_repo") is not False:
        blocked.append(
            _blocked_reason(
                "non_external_payload_ref",
                "backend_result",
                f"{field}.payload_present_in_repo",
                "generated artifacts must remain outside the repository",
            )
        )
    if isinstance(planned_ref, dict) and value != planned_ref:
        blocked.append(
            _blocked_reason(
                "artifact_path_mismatch",
                "backend_result",
                field,
                "captured non-null artifact refs must match the 15.12 invocation plan",
            )
        )


def _validate_artifact_paths(
    value: Any,
    *,
    terminal_status: str | None,
    job_id: str | None,
    planned_artifact_paths: Any,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    before = len(blocked)
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "backend_result",
                "artifact_paths",
                "captured artifact_paths must be an object",
            )
        )
        return None

    required = frozenset(ARTIFACT_FIELDS)
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "artifact_paths_invalid",
                "backend_result",
                "artifact_paths",
                "captured artifact_paths must match the 15.1 artifact field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    if not _is_non_empty_string(job_id):
        blocked.append(
            _blocked_reason(
                "result_invocation_mismatch",
                "backend_result",
                "job_id",
                "artifact paths require a bound invocation job_id",
            )
        )
        return None

    planned = planned_artifact_paths if isinstance(planned_artifact_paths, dict) else {}
    if terminal_status == "succeeded":
        required_non_null = frozenset(ARTIFACT_FIELDS)
    elif terminal_status in {"failed", "cancelled"}:
        required_non_null = frozenset(("log", "metrics"))
    else:
        required_non_null = frozenset()
    for name in ARTIFACT_FIELDS:
        _validate_external_artifact_ref(
            value[name],
            field=f"artifact_paths.{name}",
            job_id=job_id,
            planned_ref=planned.get(name),
            blocked=blocked,
            allow_null=name not in required_non_null,
        )
    return deepcopy(value) if len(blocked) == before else None


def _validate_error(
    value: Any,
    terminal_status: str | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    before = len(blocked)
    if terminal_status == "failed" and value is None:
        blocked.append(
            _blocked_reason(
                "terminal_error_required",
                "backend_result",
                "error",
                "failed captures require structured error details",
            )
        )
        return None
    if terminal_status == "succeeded" and value is not None:
        blocked.append(
            _blocked_reason(
                "terminal_error_forbidden",
                "backend_result",
                "error",
                "succeeded captures must keep error null",
            )
        )
        return None
    if value is None:
        return None
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "backend_result",
                "error",
                "terminal error must be null or a structured object",
            )
        )
        return None

    required = frozenset(("code", "message", "stage", "retryable"))
    missing = sorted(required - set(value))
    extra = sorted(set(value) - required)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "backend_result",
                "error",
                "terminal error must match the 15.1 structured error field set",
                details={"missing": missing, "extra": extra},
            )
        )
        return None
    if not all(_is_non_empty_string(value[name]) for name in ("code", "message", "stage")):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "backend_result",
                "error",
                "terminal error code, message, and stage must be non-empty strings",
            )
        )
    if not isinstance(value["retryable"], bool):
        blocked.append(
            _blocked_reason(
                "terminal_error_invalid",
                "backend_result",
                "error.retryable",
                "terminal error retryable must be boolean",
            )
        )
    return deepcopy(value) if len(blocked) == before else None


def _validate_backend_result(
    value: Any,
    *,
    invocation_plan_record: dict[str, Any] | None,
    blocked: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        blocked.append(
            _blocked_reason(
                "backend_result_invalid",
                "backend_result",
                "backend_result",
                "backend result must be a metadata object",
            )
        )
        return None

    result = deepcopy(value)
    required = frozenset(
        (
            "job_id",
            "invocation_token",
            "invocation_plan_hash",
            "backend",
            "status",
            "timings",
            "resource_snapshot",
            "artifact_paths",
            "error",
        )
    )
    forbidden_text = sorted(FORBIDDEN_RESULT_TEXT_FIELDS & set(result))
    if forbidden_text:
        blocked.append(
            _blocked_reason(
                "raw_text_forbidden",
                "backend_result",
                ",".join(forbidden_text),
                "captured backend results must not carry raw prompt or generated text",
            )
        )
    missing = sorted(required - set(result))
    extra = sorted((set(result) - required) - FORBIDDEN_RESULT_TEXT_FIELDS)
    if missing or extra:
        blocked.append(
            _blocked_reason(
                "backend_result_invalid",
                "backend_result",
                "backend_result",
                "backend result must match the capture metadata field set and omit model/adapter payload refs",
                details={"missing": missing, "extra": extra},
            )
        )
        return None

    invocation = invocation_plan_record.get("invocation_plan") if invocation_plan_record else None
    planned_artifacts = invocation.get("artifact_paths") if isinstance(invocation, dict) else None
    expected_bindings = {
        "job_id": invocation_plan_record.get("job_id") if invocation_plan_record else None,
        "invocation_token": invocation_plan_record.get("invocation_token") if invocation_plan_record else None,
        "invocation_plan_hash": invocation_plan_record.get("invocation_plan_hash") if invocation_plan_record else None,
        "backend": invocation_plan_record.get("backend") if invocation_plan_record else None,
    }
    mismatches = [
        {"field": field, "expected": expected, "actual": result.get(field)}
        for field, expected in expected_bindings.items()
        if expected is not None and result.get(field) != expected
    ]
    if mismatches:
        blocked.append(
            _blocked_reason(
                "result_invocation_mismatch",
                "backend_result",
                "invocation_binding",
                "backend result must bind to the same job, token, plan hash, and backend as 15.12",
                details={"mismatches": mismatches},
            )
        )

    status = result.get("status")
    if not isinstance(status, str) or status not in TERMINAL_STATUSES:
        blocked.append(
            _blocked_reason(
                "terminal_status_invalid",
                "backend_result",
                "status",
                "backend result status must be succeeded, failed, or cancelled",
                details={"status": status},
            )
        )
        terminal_status = None
    else:
        terminal_status = status

    timings = _validate_timings(result.get("timings"), blocked)
    resources = _validate_resource_snapshot(result.get("resource_snapshot"), blocked)
    artifacts = _validate_artifact_paths(
        result.get("artifact_paths"),
        terminal_status=terminal_status,
        job_id=result.get("job_id"),
        planned_artifact_paths=planned_artifacts,
        blocked=blocked,
    )
    error = _validate_error(result.get("error"), terminal_status, blocked)

    if timings is not None:
        result["timings"] = timings
    if resources is not None:
        result["resource_snapshot"] = resources
    if artifacts is not None:
        result["artifact_paths"] = artifacts
    result["error"] = error
    return result


def plan_runtime_invocation_result_capture(
    backend_invocation_plan: dict[str, Any],
    backend_result: dict[str, Any],
) -> dict[str, Any]:
    """Normalize one caller-provided backend result without side effects."""

    plan_copy = deepcopy(backend_invocation_plan)
    result_copy = deepcopy(backend_result)
    blocked: list[dict[str, Any]] = []

    invocation_plan_record = _validate_invocation_plan(plan_copy, blocked)
    result = _validate_backend_result(result_copy, invocation_plan_record=invocation_plan_record, blocked=blocked)

    completion_input_metadata: dict[str, Any] | None = None
    result_capture_hash: str | None = None
    result_capture_token: str | None = None
    if not blocked and invocation_plan_record is not None and result is not None:
        completion_input_metadata = {
            "completion_task_id": COMPLETION_TASK_ID,
            "job_id": result["job_id"],
            "terminal_status": result["status"],
            "backend": result["backend"],
            "invocation_token": result["invocation_token"],
            "invocation_plan_hash": result["invocation_plan_hash"],
            "timings": deepcopy(result["timings"]),
            "resource_snapshot": deepcopy(result["resource_snapshot"]),
            "artifact_paths": deepcopy(result["artifact_paths"]),
            "error": deepcopy(result["error"]),
        }
        result_capture_hash = _canonical_hash(completion_input_metadata)
        result_capture_token = _canonical_hash(
            {
                "job_id": result["job_id"],
                "invocation_token": result["invocation_token"],
                "invocation_plan_hash": result["invocation_plan_hash"],
                "backend": result["backend"],
                "status": result["status"],
                "result_capture_hash": result_capture_hash,
                "runtime_state_root": RUNTIME_ROOT,
            }
        )

    return {
        "schema_version": 1,
        "record_type": RECORD_TYPE,
        "task_id": TASK_ID,
        "runtime_state_root": RUNTIME_ROOT,
        "read_only": True,
        "dry_run_only": True,
        "job_id": result.get("job_id") if isinstance(result, dict) else None,
        "invocation_token": result.get("invocation_token") if isinstance(result, dict) else None,
        "invocation_plan_hash": result.get("invocation_plan_hash") if isinstance(result, dict) else None,
        "backend": result.get("backend") if isinstance(result, dict) else None,
        "status": result.get("status") if isinstance(result, dict) else None,
        "completion_input_metadata": completion_input_metadata,
        "result_capture_hash": result_capture_hash,
        "result_capture_token": result_capture_token,
        "would_capture": not blocked,
        "side_effects": dict(SCOPE_SIDE_EFFECTS),
        "blocked_reasons": blocked,
    }


def require_runtime_invocation_result_capture(
    backend_invocation_plan: dict[str, Any],
    backend_result: dict[str, Any],
) -> dict[str, Any]:
    """Return the capture record or raise when result metadata is blocked."""

    capture = plan_runtime_invocation_result_capture(backend_invocation_plan, backend_result)
    if not capture["would_capture"]:
        raise RuntimeInvocationResultCaptureError(capture)
    return capture
